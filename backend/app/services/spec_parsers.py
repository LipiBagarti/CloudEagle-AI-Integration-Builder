"""Parsers for OpenAPI (JSON/YAML) and HTML API documentation using BeautifulSoup."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import yaml
from bs4 import BeautifulSoup, Comment

from app.core.exceptions import DocumentationParseError, SsrfBlockedError
from app.models.schemas import (
    AuthMethodDetail,
    DocsSpec,
    EndpointSpec,
    RequestParameter,
    ResponseSchemaField,
)

HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options")
ENDPOINT_REGEX = re.compile(
    r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[A-Za-z0-9_.\-/{}:]+)", re.IGNORECASE
)
URL_REGEX = re.compile(r"https?://[A-Za-z0-9.\-]+\.[A-Za-z]{2,}(?:/[A-Za-z0-9_.\-/]*)?")
SPEC_LINK_REGEX = re.compile(
    r"""(?:spec-url|api-description-url|configUrl|url)\s*[:=]\s*["']([^"']+\.(?:json|ya?ml)[^"']*)["']""",
    re.IGNORECASE,
)


def _resolve_ref(doc: Dict[str, Any], node: Any, depth: int = 0) -> Any:
    """Safely resolve local JSON Pointer $ref definitions with cycle protection."""
    if depth > 5 or not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return node

    target: Any = doc
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(target, dict) and part in target:
            target = target[part]
        else:
            return node
    return _resolve_ref(doc, target, depth + 1)


def _collect_schema_properties(
    doc: Dict[str, Any], schema: Any, depth: int = 0
) -> Tuple[Dict[str, Any], set[str]]:
    """Collect object properties and required keys across $ref, allOf, oneOf, and anyOf."""
    if depth > 4 or not isinstance(schema, dict):
        return {}, set()

    resolved = _resolve_ref(doc, schema, depth)
    if not isinstance(resolved, dict):
        return {}, set()

    merged_props: Dict[str, Any] = {}
    required_set: set[str] = set()

    if isinstance(resolved.get("required"), list):
        required_set.update(str(r) for r in resolved["required"])

    if isinstance(resolved.get("properties"), dict):
        merged_props.update(resolved["properties"])

    for kw in ("allOf", "oneOf", "anyOf"):
        variants = resolved.get(kw)
        if not isinstance(variants, list):
            continue
        iterable = variants if kw == "allOf" else variants[:2]
        for sub_schema in iterable:
            sub_props, sub_req = _collect_schema_properties(doc, sub_schema, depth + 1)
            merged_props.update(sub_props)
            required_set.update(sub_req)

    return merged_props, required_set


def _extract_schema_fields(doc: Dict[str, Any], schema: Any, depth: int = 0) -> List[str]:
    if depth > 3 or not isinstance(schema, dict):
        return []
    resolved = _resolve_ref(doc, schema, depth)
    if not isinstance(resolved, dict):
        return []

    fields: List[str] = []
    props, _ = _collect_schema_properties(doc, resolved, depth)

    if props:
        for prop_name, prop_schema in list(props.items())[:12]:
            prop_resolved = _resolve_ref(doc, prop_schema, depth + 1)
            if isinstance(prop_resolved, dict):
                prop_type = str(prop_resolved.get("type") or "object")
                nested_props, _ = _collect_schema_properties(doc, prop_resolved, depth + 1)
                if nested_props and depth < 1:
                    for sub_name, sub_schema in list(nested_props.items())[:4]:
                        sub_res = _resolve_ref(doc, sub_schema, depth + 2)
                        sub_type = sub_res.get("type", "any") if isinstance(sub_res, dict) else "any"
                        fields.append(f"{prop_name}.{sub_name}: {sub_type}")
                    continue
                if prop_type == "array" and isinstance(prop_resolved.get("items"), dict) and depth < 1:
                    item_props, _ = _collect_schema_properties(doc, prop_resolved["items"], depth + 1)
                    if item_props:
                        for sub_name, sub_schema in list(item_props.items())[:4]:
                            sub_res = _resolve_ref(doc, sub_schema, depth + 2)
                            sub_type = sub_res.get("type", "any") if isinstance(sub_res, dict) else "any"
                            fields.append(f"{prop_name}[].{sub_name}: {sub_type}")
                        continue
            else:
                prop_type = "any"
            fields.append(f"{prop_name}: {prop_type}")
    elif resolved.get("type") == "array" and isinstance(resolved.get("items"), dict):
        item_fields = _extract_schema_fields(doc, resolved["items"], depth + 1)
        if item_fields:
            fields.extend([f"[]{f}" for f in item_fields[:8]])
        else:
            fields.append("array<object>")
    elif resolved.get("type"):
        fields.append(str(resolved.get("type")))
    return fields[:12]


def _extract_body_parameters(doc: Dict[str, Any], body_schema: Any) -> List[RequestParameter]:
    """Convert an OpenAPI 3 requestBody or Swagger 2 body schema into RequestParameter list."""
    props, req_fields = _collect_schema_properties(doc, body_schema)
    params: List[RequestParameter] = []
    for b_name, b_schema in list(props.items())[:10]:
        b_res = _resolve_ref(doc, b_schema)
        b_type = b_res.get("type", "string") if isinstance(b_res, dict) else "string"
        params.append(
            RequestParameter(
                name=str(b_name),
                location="body",
                param_type=str(b_type),
                required=b_name in req_fields,
                description=str(b_res.get("description") or "")[:240]
                if isinstance(b_res, dict)
                else "",
            )
        )
    return params


def _looks_like_openapi(data: Any) -> bool:
    return isinstance(data, dict) and (
        "openapi" in data or "swagger" in data or ("paths" in data and isinstance(data["paths"], dict))
    )


def _expand_server_url(server_obj: Dict[str, Any], source_url: str) -> str:
    raw_srv = str(server_obj.get("url") or "").strip()
    if not raw_srv:
        return ""
    variables = server_obj.get("variables")
    if isinstance(variables, dict):
        for var_name, var_def in variables.items():
            if isinstance(var_def, dict) and var_def.get("default") is not None:
                raw_srv = raw_srv.replace(f"{{{var_name}}}", str(var_def["default"]))
    return urljoin(source_url, raw_srv) if raw_srv.startswith("/") else raw_srv


def try_parse_openapi_text(
    raw_text: str,
    source_url: str,
    app_name: str,
    source_label: str = "openapi_parser",
) -> Optional[DocsSpec]:
    """Attempt to parse JSON or YAML text as OpenAPI 2.0/3.x specification."""
    stripped = (raw_text or "").lstrip("\ufeff \t\r\n")
    if not stripped:
        return None

    parsed_obj: Any = None
    detected_fmt = "json"
    if stripped.startswith("{"):
        try:
            parsed_obj = json.loads(stripped)
        except json.JSONDecodeError:
            return None
    elif not stripped.startswith("<"):
        try:
            parsed_obj = yaml.safe_load(stripped)
            detected_fmt = "yaml"
        except yaml.YAMLError:
            return None
    else:
        return None

    if not _looks_like_openapi(parsed_obj):
        return None

    return parse_openapi_dict(
        doc=parsed_obj,
        source_url=source_url,
        app_name=app_name,
        extraction_source=f"{source_label}_{detected_fmt}",
        format_hint=detected_fmt.upper(),
    )


def parse_openapi_dict(
    doc: Dict[str, Any],
    source_url: str,
    app_name: str,
    extraction_source: str = "openapi_json",
    format_hint: str = "JSON",
) -> DocsSpec:
    """Extract endpoints, parameters, response schemas, auth, rate limits, and pagination from OpenAPI."""
    info = doc.get("info") if isinstance(doc.get("info"), dict) else {}
    info_desc = str(info.get("description") or "")
    info_title = str(info.get("title") or app_name)

    spec_version = str(doc.get("openapi") or doc.get("swagger") or "3.0")
    spec_prefix = "Swagger" if "swagger" in doc else "OpenAPI"
    spec_format = f"{spec_prefix} {spec_version} ({format_hint})"

    # Base URL extraction (OpenAPI 3 servers or Swagger 2 host/basePath)
    base_url = ""
    servers = doc.get("servers")
    if isinstance(servers, list) and servers and isinstance(servers[0], dict):
        base_url = _expand_server_url(servers[0], source_url)
    if not base_url and doc.get("host"):
        schemes = doc.get("schemes") or ["https"]
        scheme = schemes[0] if isinstance(schemes, list) and schemes else "https"
        base_path = str(doc.get("basePath") or "")
        base_url = f"{scheme}://{doc['host']}{base_path}"
    if not base_url:
        parsed_src = urlparse(source_url)
        base_url = f"{parsed_src.scheme or 'https'}://{parsed_src.netloc or 'api.example.com'}"

    # Security schemes extraction
    components = doc.get("components") if isinstance(doc.get("components"), dict) else {}
    raw_schemes = components.get("securitySchemes") or doc.get("securityDefinitions") or {}
    auth_methods: List[AuthMethodDetail] = []

    if isinstance(raw_schemes, dict):
        for scheme_name, scheme_def in raw_schemes.items():
            scheme_def = _resolve_ref(doc, scheme_def)
            if not isinstance(scheme_def, dict):
                continue
            s_type = str(scheme_def.get("type") or "unknown")
            s_low = s_type.lower()
            location = "Authorization header"
            scopes: List[str] = []
            desc_extra: List[str] = []

            if s_low == "apikey":
                location = f"{scheme_def.get('in', 'header')}: {scheme_def.get('name', 'X-API-Key')}"
            elif s_low == "http":
                http_scheme = str(scheme_def.get("scheme") or "bearer")
                bearer_fmt = scheme_def.get("bearerFormat")
                location = f"Authorization: {http_scheme.title()}" + (f" ({bearer_fmt})" if bearer_fmt else "")
            elif s_low == "basic":
                location = "Authorization: Basic"
            elif s_low == "oauth2":
                location = "Authorization: Bearer (OAuth 2.0)"
                flows = scheme_def.get("flows") or {}
                if isinstance(flows, dict):
                    for flow_name, flow_val in flows.items():
                        if isinstance(flow_val, dict):
                            if isinstance(flow_val.get("scopes"), dict):
                                scopes.extend(list(flow_val["scopes"].keys()))
                            if flow_val.get("tokenUrl"):
                                desc_extra.append(f"{flow_name} tokenUrl={flow_val['tokenUrl']}")
                elif isinstance(scheme_def.get("scopes"), dict):
                    scopes.extend(list(scheme_def["scopes"].keys()))
                if scheme_def.get("tokenUrl"):
                    desc_extra.append(f"tokenUrl={scheme_def['tokenUrl']}")
            elif s_low == "openidconnect":
                location = "Authorization: Bearer (OpenID Connect)"
                if scheme_def.get("openIdConnectUrl"):
                    desc_extra.append(f"discovery={scheme_def['openIdConnectUrl']}")

            raw_desc = str(scheme_def.get("description") or "").strip()
            combined_desc = raw_desc or ("; ".join(desc_extra) if desc_extra else "")

            auth_methods.append(
                AuthMethodDetail(
                    name=str(scheme_name),
                    scheme_type=s_type,
                    location=location[:120],
                    scopes=sorted(set(scopes))[:12],
                    description=combined_desc[:280],
                )
            )

    # Check global security references if no securitySchemes definitions were explicit
    global_security = doc.get("security") if isinstance(doc.get("security"), list) else []
    if not auth_methods and global_security:
        for sec_item in global_security[:3]:
            if isinstance(sec_item, dict):
                for sec_name, sec_scopes in sec_item.items():
                    auth_methods.append(
                        AuthMethodDetail(
                            name=str(sec_name),
                            scheme_type="declared",
                            location="Authorization header",
                            scopes=[str(s) for s in (sec_scopes or [])][:10],
                            description="Declared in OpenAPI global security requirement.",
                        )
                    )

    auth_summary = (
        " + ".join(f"{m.name} ({m.scheme_type})" for m in auth_methods[:3])
        if auth_methods
        else "Not explicitly documented (no securitySchemes declared)"
    )

    # Paths & Operations extraction
    paths = doc.get("paths") if isinstance(doc.get("paths"), dict) else {}
    endpoints: List[EndpointSpec] = []
    param_names_seen: List[str] = []
    response_fields_seen: List[str] = []
    rate_limit_clues: List[str] = []
    pagination_clues: List[str] = [info_desc]

    for k, v in info.items():
        if "rate" in str(k).lower():
            rate_limit_clues.append(f"{k}: {v}")

    for path_str, raw_path_item in list(paths.items())[:60]:
        path_item = _resolve_ref(doc, raw_path_item)
        if not isinstance(path_item, dict):
            continue
        path_level_params = path_item.get("parameters") if isinstance(path_item.get("parameters"), list) else []

        for method_key in HTTP_METHODS:
            op = path_item.get(method_key)
            if not isinstance(op, dict):
                continue

            op_desc = str(op.get("description") or "")
            op_summary = str(op.get("summary") or "")
            if any(tok in op_desc.lower() for tok in ("rate", "throttl", "429", "quota", "requests per")):
                rate_limit_clues.append(op_desc)
            if any(tok in op_desc.lower() for tok in ("paginat", "cursor", "offset", "page_token")):
                pagination_clues.append(op_desc)

            op_params = list(path_level_params) + (
                op.get("parameters") if isinstance(op.get("parameters"), list) else []
            )
            extracted_params: List[RequestParameter] = []

            for raw_p in op_params[:20]:
                p = _resolve_ref(doc, raw_p)
                if not isinstance(p, dict) or not p.get("name"):
                    continue
                p_name = str(p["name"])
                p_in = str(p.get("in") or "query").lower()

                # Swagger 2.0 in: body embeds schema directly in the parameter object
                if p_in == "body" and isinstance(p.get("schema"), dict):
                    body_params = _extract_body_parameters(doc, p["schema"])
                    if body_params:
                        for bp in body_params:
                            param_names_seen.append(bp.name.lower())
                        extracted_params.extend(body_params)
                        continue

                if p_in not in ("query", "path", "header", "cookie", "body"):
                    p_in = "query"
                p_schema = _resolve_ref(doc, p.get("schema") or {})
                p_type = (
                    str(p_schema.get("type") or "string")
                    if isinstance(p_schema, dict)
                    else str(p.get("type") or "string")
                )
                param_names_seen.append(p_name.lower())
                extracted_params.append(
                    RequestParameter(
                        name=p_name,
                        location=p_in,  # type: ignore[arg-type]
                        param_type=p_type,
                        required=bool(p.get("required", False)),
                        description=str(p.get("description") or "")[:280],
                    )
                )

            # OpenAPI 3 requestBody fields
            req_body = _resolve_ref(doc, op.get("requestBody"))
            if isinstance(req_body, dict) and isinstance(req_body.get("content"), dict):
                for media_obj in list(req_body["content"].values())[:1]:
                    if isinstance(media_obj, dict) and isinstance(media_obj.get("schema"), dict):
                        body_params = _extract_body_parameters(doc, media_obj["schema"])
                        for bp in body_params:
                            param_names_seen.append(bp.name.lower())
                        extracted_params.extend(body_params)

            # Responses & Response Schemas
            raw_responses = op.get("responses") if isinstance(op.get("responses"), dict) else {}
            extracted_responses: List[ResponseSchemaField] = []
            for status_code, resp_obj in list(raw_responses.items())[:5]:
                resp_res = _resolve_ref(doc, resp_obj)
                if not isinstance(resp_res, dict):
                    continue
                resp_desc = str(resp_res.get("description") or "")[:280]
                if str(status_code) == "429" and resp_desc:
                    rate_limit_clues.append(resp_desc)
                if isinstance(resp_res.get("headers"), dict):
                    for hdr_name in resp_res["headers"].keys():
                        hdr_str = str(hdr_name)
                        if "rate" in hdr_str.lower() or "retry" in hdr_str.lower():
                            rate_limit_clues.append(hdr_str)
                        if hdr_str.lower() == "link":
                            pagination_clues.append('Link rel="next" header')

                fields: List[str] = []
                ctype = "application/json"
                if isinstance(resp_res.get("content"), dict) and resp_res["content"]:
                    ctype = next(iter(resp_res["content"].keys()))
                    media = resp_res["content"][ctype]
                    if isinstance(media, dict) and media.get("schema"):
                        fields = _extract_schema_fields(doc, media["schema"])
                elif isinstance(resp_res.get("schema"), dict):
                    fields = _extract_schema_fields(doc, resp_res["schema"])

                response_fields_seen.extend(f.lower() for f in fields)
                extracted_responses.append(
                    ResponseSchemaField(
                        status_code=str(status_code),
                        content_type=str(ctype)[:80],
                        description=resp_desc,
                        fields=fields[:12],
                    )
                )

            purpose = (op_summary or op_desc or f"{method_key.upper()} {path_str}")[:380]
            endpoints.append(
                EndpointSpec(
                    method=method_key.upper(),  # type: ignore[arg-type]
                    path=str(path_str),
                    purpose=purpose,
                    parameters=extracted_params[:20],
                    response_schemas=extracted_responses,
                )
            )

    if not endpoints:
        raise DocumentationParseError(
            "OpenAPI specification parsed cleanly, but contained no API path operations."
        )

    rate_limit = _detect_rate_limit(info_desc + "\n" + " ".join(rate_limit_clues))
    pagination_style = _detect_pagination(
        " ".join(pagination_clues),
        param_names_seen,
        response_fields_seen,
    )

    summary_text = (
        info_desc.strip()[:500]
        or f"Extracted {len(endpoints)} endpoints from {spec_format} for {info_title}."
    )

    return DocsSpec(
        base_url=base_url.rstrip("/"),
        auth_method=auth_summary,
        auth_methods=auth_methods,
        rate_limit=rate_limit,
        pagination_style=pagination_style,
        spec_confidence="98%",
        extraction_source=extraction_source,
        spec_format=spec_format,
        summary=summary_text,
        endpoints=endpoints[:50],
    )


def _detect_rate_limit(text: str) -> str:
    rate_match = re.search(
        r"(\d[\d,]*\+?\s*(?:requests?|req|calls?)\s*(?:/|per)\s*(?:10\s*)?(?:sec(?:ond)?|min(?:ute)?|hour|day)s?)",
        text,
        re.IGNORECASE,
    )
    headers: List[str] = []
    if re.search(r"X-RateLimit", text, re.I):
        headers.append("X-RateLimit-*")
    elif re.search(r"RateLimit-Remaining|RateLimit-Limit", text, re.I):
        headers.append("RateLimit-*")
    if re.search(r"Retry-After", text, re.I):
        headers.append("Retry-After")

    if rate_match and headers:
        return f"{rate_match.group(1)} ({', '.join(headers)})"
    if rate_match:
        return rate_match.group(1)
    if headers:
        return f"HTTP 429 throttling ({', '.join(headers)})"
    if "429" in text:
        return "HTTP 429 rate-limit throttling detected"
    return "Not explicitly documented"


def _detect_pagination(
    text: str,
    param_names: List[str],
    response_fields: List[str],
) -> str:
    joined_params = " ".join(param_names)
    joined_resp = " ".join(response_fields)
    combined = f"{text} {joined_params} {joined_resp}".lower()

    for token in (
        "next_page_token",
        "page_token",
        "next_cursor",
        "start_cursor",
        "endcursor",
        "starting_after",
        "after",
        "cursor",
    ):
        if token in combined:
            return f"Cursor pagination ({token})"
    if "@odata.nextlink" in combined:
        return "OData @odata.nextLink pagination"
    if "link" in combined and ('rel="next"' in combined or "rel='next'" in combined):
        return "RFC 8288 Link header pagination"
    if "offset" in combined and "limit" in combined:
        return "Offset / Limit pagination (offset + limit)"
    if "skip" in combined and ("take" in combined or "limit" in combined):
        return "Skip / Limit pagination"
    if "page" in param_names and (
        "per_page" in param_names or "page_size" in param_names or "limit" in param_names or "count" in param_names
    ):
        return "Page-number pagination (page + limit/per_page)"
    if "limit" in param_names or "page_size" in param_names:
        return "Limit-based pagination"
    return "Not explicitly documented"


def _extract_tables_from_section(container: Any) -> Tuple[List[RequestParameter], List[ResponseSchemaField]]:
    params: List[RequestParameter] = []
    if not container:
        return params, []

    for table in container.find_all("table")[:2]:
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        headers = [th.get_text(" ", strip=True).lower() for th in rows[0].find_all(["th", "td"])]
        if not any(h in ("parameter", "name", "field", "param", "attribute") for h in headers):
            continue
        for tr in rows[1:15]:
            cols = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            if not cols or not cols[0]:
                continue
            name = cols[0][:80]
            loc = "query"
            p_type = "string"
            required = False
            desc = ""
            for idx, hdr in enumerate(headers):
                if idx >= len(cols):
                    break
                val = cols[idx]
                if "in" == hdr or "location" in hdr:
                    low = val.lower()
                    if low in ("query", "path", "header", "cookie", "body"):
                        loc = low
                elif "type" in hdr:
                    p_type = val[:40] or "string"
                elif "req" in hdr:
                    required = val.lower() in ("true", "yes", "required", "1")
                elif "desc" in hdr:
                    desc = val[:240]
            params.append(
                RequestParameter(
                    name=name,
                    location=loc,  # type: ignore[arg-type]
                    param_type=p_type,
                    required=required,
                    description=desc,
                )
            )
    return params, []


def parse_html_documentation(
    html_text: str,
    source_url: str,
    app_name: str,
    fetch_linked_spec: Optional[Callable[[str], Optional[str]]] = None,
    source_label: str = "html_beautifulsoup",
) -> Tuple[DocsSpec, str]:
    """Parse HTML API documentation safely using BeautifulSoup.

    Returns (DocsSpec, cleaned_text_excerpt_for_llm).
    """
    soup = BeautifulSoup(html_text, "lxml")

    # Check for linked OpenAPI specs before removing non-content tags
    if fetch_linked_spec is not None:
        candidate_links: List[str] = []
        for redoc_el in soup.find_all(["redoc", "elements-api", "rapi-doc"]):
            for attr in ("spec-url", "api-description-url"):
                if redoc_el.get(attr):
                    candidate_links.append(str(redoc_el.get(attr)))
        for link_el in soup.find_all(["a", "link"], href=True):
            href = str(link_el["href"])
            if re.search(r"(openapi|swagger|api-docs).*\.(json|ya?ml)(\?.*)?$", href, re.I):
                candidate_links.append(href)
        for match in SPEC_LINK_REGEX.findall(html_text):
            candidate_links.append(match)

        seen_candidates: set[str] = set()
        for rel_or_abs in candidate_links[:5]:
            spec_url = urljoin(source_url, rel_or_abs.strip())
            if spec_url in seen_candidates:
                continue
            seen_candidates.add(spec_url)
            try:
                linked_text = fetch_linked_spec(spec_url)
            except SsrfBlockedError:
                raise
            if linked_text:
                parsed_spec = try_parse_openapi_text(
                    linked_text,
                    source_url=spec_url,
                    app_name=app_name,
                    source_label="openapi_linked",
                )
                if parsed_spec:
                    return parsed_spec, (parsed_spec.summary or "")

    # Strip untrusted executable/active tags & HTML comments
    for tag in soup(["script", "style", "noscript", "iframe", "object", "embed", "svg"]):
        tag.decompose()
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        comment.extract()

    clean_text = soup.get_text("\n", strip=True)
    if len(clean_text) < 40:
        raise DocumentationParseError(
            "Fetched HTML document contained insufficient text content (page may require JavaScript rendering or authentication)."
        )

    # Extract Base URL
    base_url = ""
    for code_el in soup.find_all(["code", "pre", "p"]):
        txt = code_el.get_text(" ", strip=True)
        for candidate in URL_REGEX.findall(txt):
            if "api." in candidate or "/api" in candidate or "/v1" in candidate or "/v2" in candidate:
                base_url = candidate.rstrip("/")
                break
        if base_url:
            break
    if not base_url:
        parsed_src = urlparse(source_url)
        host = re.sub(r"^(www\.|developers?\.|docs\.)", "", parsed_src.hostname or "", flags=re.I)
        base_url = f"https://api.{host}" if host else "https://api.example.com"

    # Extract Endpoints and surrounding parameter/response context
    endpoints_map: Dict[Tuple[str, str], EndpointSpec] = {}
    all_param_names: List[str] = []
    all_resp_fields: List[str] = []

    for el in soup.find_all(["article", "section", "div", "p", "li", "code", "pre", "h2", "h3", "h4"]):
        block_text = el.get_text(" ", strip=True)
        if len(block_text) > 1800:
            continue
        matches = ENDPOINT_REGEX.findall(block_text)
        if not matches:
            continue

        params, _ = _extract_tables_from_section(el)
        for p in params:
            all_param_names.append(p.name.lower())

        resp_fields: List[str] = []
        resp_match = re.search(r"Response\s+(\d{3})[^:]*:\s*(.+)$", block_text, re.I)
        if resp_match:
            field_tokens = re.findall(r"\b[a-zA-Z_][a-zA-Z0-9_.\[\]]*\b", resp_match.group(2))
            resp_fields = [tok for tok in field_tokens if tok.lower() not in ("json", "fields", "response")][:10]
            all_resp_fields.extend(f.lower() for f in resp_fields)

        for method, path in matches:
            method_upper = method.upper()
            key = (method_upper, path)
            if key in endpoints_map:
                existing = endpoints_map[key]
                if not existing.parameters and params:
                    existing.parameters = params
                if not existing.response_schemas and resp_fields:
                    existing.response_schemas = [
                        ResponseSchemaField(status_code="200", fields=resp_fields)
                    ]
                continue

            purpose = re.sub(rf"{re.escape(method)}\s+{re.escape(path)}\s*[—\-:]?\s*", "", block_text, flags=re.I)
            purpose = purpose.split("Parameter")[0].strip()[:260] or f"{method_upper} {path}"

            endpoints_map[key] = EndpointSpec(
                method=method_upper,  # type: ignore[arg-type]
                path=path,
                purpose=purpose,
                parameters=params,
                response_schemas=(
                    [ResponseSchemaField(status_code="200", fields=resp_fields)]
                    if resp_fields
                    else []
                ),
            )

    endpoints = list(endpoints_map.values())[:50]
    if not endpoints:
        raise DocumentationParseError(
            "Could not extract any API endpoints from the HTML documentation. Provide a direct OpenAPI JSON/YAML URL or a static HTML API reference page."
        )

    # Extract authentication methods from clean text
    auth_methods: List[AuthMethodDetail] = []
    scopes = sorted(set(re.findall(r"\b([a-z][a-z0-9._-]+:(?:read|write|admin)|[a-z]+\.[a-z.]+\.read)\b", clean_text)))[:12]

    if re.search(r"oauth\s*2\.?0", clean_text, re.I):
        auth_methods.append(
            AuthMethodDetail(
                name="OAuth 2.0",
                scheme_type="oauth2",
                location="Authorization: Bearer",
                scopes=scopes,
                description="OAuth 2.0 Bearer access token authentication detected in documentation.",
            )
        )
    elif re.search(r"bearer\s+token|authorization:\s*bearer", clean_text, re.I):
        auth_methods.append(
            AuthMethodDetail(
                name="Bearer Token",
                scheme_type="http_bearer",
                location="Authorization: Bearer",
                scopes=scopes,
                description="Bearer token authorization header detected in documentation.",
            )
        )

    api_key_match = re.search(r"\b(X-[A-Za-z-]*Key|X-[A-Za-z-]*Token|api_key)\b", clean_text, re.I)
    if api_key_match:
        auth_methods.append(
            AuthMethodDetail(
                name="API Key",
                scheme_type="apiKey",
                location=f"header: {api_key_match.group(1)}",
                description="API Key header authentication detected in documentation.",
            )
        )

    if not auth_methods and re.search(r"\bBasic\s+Auth|Authorization:\s*Basic\b", clean_text, re.I):
        auth_methods.append(
            AuthMethodDetail(
                name="HTTP Basic Auth",
                scheme_type="http_basic",
                location="Authorization: Basic",
                description="HTTP Basic authentication detected in documentation.",
            )
        )

    auth_summary = (
        " + ".join(f"{a.name} ({a.location})" for a in auth_methods[:3])
        if auth_methods
        else "Not explicitly documented"
    )
    rate_limit = _detect_rate_limit(clean_text)
    pagination_style = _detect_pagination(clean_text, all_param_names, all_resp_fields)

    title_tag = soup.title.get_text(" ", strip=True) if soup.title else app_name
    spec = DocsSpec(
        base_url=base_url,
        auth_method=auth_summary,
        auth_methods=auth_methods,
        rate_limit=rate_limit,
        pagination_style=pagination_style,
        spec_confidence="92%",
        extraction_source=source_label,
        spec_format="HTML API Reference (BeautifulSoup)",
        summary=f"Extracted {len(endpoints)} endpoints from HTML documentation ({title_tag}).",
        endpoints=endpoints,
    )
    return spec, clean_text[:6000]
