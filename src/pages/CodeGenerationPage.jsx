import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Editor from '@monaco-editor/react';
import JSZip from 'jszip';
import {
  Copy,
  Check,
  Download,
  RefreshCw,
  FolderOpen,
  FileCode2,
  ArrowRight,
  Sparkles,
  Sun,
  Moon,
  SlidersHorizontal,
  ShieldCheck,
  FileDown,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { generateIntegrationFiles } from '../utils/codeGenerator';
import { ensureMonacoConfigured } from '../utils/monacoSetup';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { Button, Card, SecurityAlert } from '../components/ui';

ensureMonacoConfigured();

export function CodeGenerationPage() {
  const { activeProject, backendStatus, regenerateProjectCode, validateProjectCode } =
    useIntegrations();
  const navigate = useNavigate();

  const files = useMemo(() => {
    if (Array.isArray(activeProject.files) && activeProject.files.length > 0) {
      return activeProject.files;
    }
    return generateIntegrationFiles(activeProject);
  }, [activeProject]);

  const [selectedPath, setSelectedPath] = useState(files[0]?.path || '');
  const [copied, setCopied] = useState(false);
  const [isRegenerating, setIsRegenerating] = useState(false);
  const [isValidating, setIsValidating] = useState(false);
  const [codeError, setCodeError] = useState('');
  const [validationResult, setValidationResult] = useState(
    activeProject.codeGeneration?.validation || null
  );
  const [isDownloading, setIsDownloading] = useState(false);
  const [editorTheme, setEditorTheme] = useState('vs-dark');
  const [instruction, setInstruction] = useState(
    activeProject.codeGeneration?.customInstruction || ''
  );

  useEffect(() => {
    if (!files.some((f) => f.path === selectedPath)) {
      setSelectedPath(files[0]?.path || '');
    }
  }, [files, selectedPath]);

  useEffect(() => {
    setInstruction(activeProject.codeGeneration?.customInstruction || '');
    setValidationResult(activeProject.codeGeneration?.validation || null);
  }, [activeProject.id, activeProject.codeGeneration?.validation]);

  const activeFile = files.find((f) => f.path === selectedPath) || files[0];

  const isDemoGenerated =
    backendStatus !== 'connected'
      ? true
      : activeProject.codeGeneration?.isDemoGenerated ?? true;

  const generationLabel =
    backendStatus !== 'connected'
      ? 'Deterministic Demo Generator (Standalone Mode — No API Key)'
      : activeProject.codeGeneration?.generationLabel ||
        'Deterministic Demo Generator (No API Key Available)';

  const groupedFolders = useMemo(() => {
    const groups = new Map();
    files.forEach((file) => {
      const folder = file.folder || 'root';
      if (!groups.has(folder)) groups.set(folder, []);
      groups.get(folder).push(file);
    });
    return Array.from(groups.entries());
  }, [files]);

  const handleCopy = async () => {
    if (!activeFile) return;
    try {
      await navigator.clipboard.writeText(activeFile.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      const textarea = document.createElement('textarea');
      textarea.value = activeFile.content;
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand('copy');
      document.body.removeChild(textarea);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    }
  };

  const handleDownloadCurrentFile = () => {
    if (!activeFile) return;
    const blob = new Blob([activeFile.content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = activeFile.name;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    URL.revokeObjectURL(url);
  };

  const handleDownloadZip = async () => {
    setIsDownloading(true);
    try {
      const zip = new JSZip();
      files.forEach((file) => {
        zip.file(file.path, file.content);
      });
      const blob = await zip.generateAsync({ type: 'blob' });
      const slug = (activeProject.name || 'integration')
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-');
      const ver = activeProject.codeGeneration?.version || 'v1.0';
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${slug}-connector-${ver}.zip`;
      document.body.appendChild(anchor);
      anchor.click();
      document.body.removeChild(anchor);
      URL.revokeObjectURL(url);
    } finally {
      setIsDownloading(false);
    }
  };

  const handleRegenerate = async () => {
    setCodeError('');
    setIsRegenerating(true);
    try {
      const res = await regenerateProjectCode(activeProject.id, instruction.trim());
      if (res?.codeGeneration?.validation) {
        setValidationResult(res.codeGeneration.validation);
      }
      await new Promise((r) => setTimeout(r, 400));
    } catch (err) {
      setCodeError(err?.message || 'Code regeneration failed.');
    } finally {
      setIsRegenerating(false);
    }
  };

  const handleValidate = async () => {
    setCodeError('');
    setIsValidating(true);
    try {
      const report = await validateProjectCode(activeProject.id, files);
      setValidationResult(report);
    } catch (err) {
      setCodeError(err?.message || 'Syntax validation failed.');
    } finally {
      setIsValidating(false);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="AI Code Generation"
        description={`Inspect syntax-validated ${
          activeProject.config?.language || 'python'
        } integration modules synthesized for ${activeProject.name || 'your app'}.`}
        badge={
          <StatusBadge
            status={isDemoGenerated ? 'awaiting_approval' : 'completed'}
            label={`${activeProject.codeGeneration?.version || 'v1.0'} · ${
              isDemoGenerated ? 'Demo Mode — No Live AI API Connected' : 'Live AI'
            }`}
          />
        }
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              variant="outline"
              size="sm"
              icon={SlidersHorizontal}
              onClick={() => navigate('/configure')}
            >
              Edit Modules
            </Button>
            <Button variant="outline" size="sm" onClick={() => navigate('/sandbox')}>
              Sandbox
            </Button>
            <Button variant="primary" size="md" onClick={() => navigate('/security')}>
              Run Security Scan
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
        }
      />

      {/* Honest Generation Mode Notice */}
      <SecurityAlert
        tone={isDemoGenerated ? 'warning' : 'info'}
        title={
          isDemoGenerated
            ? 'Demo Mode — No Live AI API Connected'
            : generationLabel
        }
        action={
          validationResult && (
            <span
              className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold ${
                validationResult.valid
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-rose-100 text-rose-800'
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              {validationResult.valid ? 'AST & Security Validated' : 'Validation Issues'}
            </span>
          )
        }
      >
        {isDemoGenerated
          ? 'Built deterministically from the analyzed API spec without a live LLM API key. Configure OPENAI_API_KEY, ANTHROPIC_API_KEY, or GEMINI_API_KEY in backend/.env to use live AI synthesis.'
          : 'Synthesized via configured live AI provider and verified against Python AST & static security rules.'}
      </SecurityAlert>

      {codeError && (
        <SecurityAlert tone="danger" title="Code Generation Error" onDismiss={() => setCodeError('')}>
          {codeError}
        </SecurityAlert>
      )}

      {/* Action Toolbar */}
      <Card className="p-3.5 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-1 items-center gap-2">
          <div className="relative flex-1 max-w-xl">
            <Sparkles className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-violet-500" />
            <input
              type="text"
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder="Optional refinement (e.g. enforce 10s request timeout or filter inactive seats)"
              className="w-full rounded-xl border border-slate-200 bg-slate-50 pl-9 pr-3 py-2 text-xs text-slate-800 placeholder:text-slate-400 focus:border-violet-500 focus:bg-white focus:outline-none focus:ring-4 focus:ring-violet-500/10"
            />
          </div>
          <Button
            variant="navy"
            size="sm"
            icon={RefreshCw}
            loading={isRegenerating}
            onClick={handleRegenerate}
          >
            {isRegenerating ? 'Regenerating...' : 'Regenerate Code'}
          </Button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="xs"
            icon={editorTheme === 'vs-dark' ? Sun : Moon}
            onClick={() => setEditorTheme((t) => (t === 'vs-dark' ? 'light' : 'vs-dark'))}
          >
            {editorTheme === 'vs-dark' ? 'Light Editor' : 'Dark Navy'}
          </Button>

          <Button
            variant="outline"
            size="xs"
            icon={ShieldCheck}
            loading={isValidating}
            onClick={handleValidate}
          >
            {isValidating ? 'Validating...' : 'Validate Syntax'}
          </Button>

          <Button
            variant="outline"
            size="xs"
            icon={copied ? Check : Copy}
            onClick={handleCopy}
          >
            {copied ? 'Copied' : 'Copy Code'}
          </Button>

          <Button
            variant="outline"
            size="xs"
            icon={FileDown}
            onClick={handleDownloadCurrentFile}
            title="Download currently open file"
          >
            File
          </Button>

          <Button
            variant="secondary"
            size="xs"
            icon={Download}
            loading={isDownloading}
            onClick={handleDownloadZip}
          >
            {isDownloading ? 'Packaging ZIP...' : 'Download Generated Files'}
          </Button>
        </div>
      </Card>

      {/* Validation Banner */}
      {validationResult && (
        <SecurityAlert
          tone={validationResult.valid ? 'success' : 'danger'}
          title={validationResult.summary}
          onDismiss={() => setValidationResult(null)}
        >
          <div className="mt-2 flex flex-wrap gap-1.5">
            {(validationResult.checks || []).map((c) => (
              <span
                key={c.file_path}
                className={`inline-flex items-center gap-1 rounded-lg px-2 py-0.5 font-mono text-[11px] border ${
                  c.syntax_valid
                    ? 'bg-white/90 border-emerald-200 text-emerald-800'
                    : 'bg-white/90 border-rose-200 text-rose-800'
                }`}
                title={c.message}
              >
                {c.file_path}: {c.syntax_valid ? 'OK' : 'ERR'}
              </span>
            ))}
          </div>
          {(validationResult.security_findings || []).length > 0 && (
            <ul className="mt-2 space-y-1 text-xs">
              {validationResult.security_findings.map((finding, idx) => (
                <li key={idx} className="font-medium">
                  [{finding.severity.toUpperCase()}] {finding.file_path}: {finding.message}
                </li>
              ))}
            </ul>
          )}
        </SecurityAlert>
      )}

      {/* IDE Workspace: File Explorer + Monaco Editor */}
      <div className="rounded-2xl border border-slate-800 bg-[#0A1022] shadow-md overflow-hidden grid grid-cols-1 lg:grid-cols-12 min-h-[560px]">
        {/* File Explorer */}
        <aside className="lg:col-span-3 border-b lg:border-b-0 lg:border-r border-slate-800 bg-[#0E162E] text-slate-300 flex flex-col">
          <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              File Explorer
            </span>
            <span className="font-mono text-[11px] text-slate-500">{files.length} files</span>
          </div>

          <div className="p-2.5 space-y-3 overflow-y-auto scrollbar-dark flex-1">
            {groupedFolders.map(([folderName, folderFiles]) => (
              <div key={folderName}>
                {folderName !== 'root' && (
                  <div className="flex items-center gap-1.5 px-2 py-1 text-xs font-medium text-slate-400">
                    <FolderOpen className="h-3.5 w-3.5 text-violet-400" />
                    <span className="font-mono">{folderName}/</span>
                  </div>
                )}
                <div className={folderName !== 'root' ? 'pl-3 space-y-0.5' : 'space-y-0.5'}>
                  {folderFiles.map((file) => {
                    const isActive = file.path === activeFile?.path;
                    return (
                      <button
                        key={file.path}
                        type="button"
                        onClick={() => setSelectedPath(file.path)}
                        className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition cursor-pointer ${
                          isActive
                            ? 'bg-violet-500/20 text-white font-medium ring-1 ring-violet-500/40'
                            : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-200'
                        }`}
                      >
                        <span className="flex items-center gap-2 min-w-0">
                          <FileCode2
                            className={`h-3.5 w-3.5 shrink-0 ${
                              isActive ? 'text-violet-400' : 'text-slate-500'
                            }`}
                          />
                          <span className="font-mono truncate">{file.name}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>

          <div className="border-t border-slate-800 px-4 py-3 text-[11px] text-slate-400 space-y-1">
            <div className="flex justify-between">
              <span>Target Runtime</span>
              <span className="font-mono text-slate-200 capitalize">
                {activeProject.config?.language}
              </span>
            </div>
            <div className="flex justify-between">
              <span>Generated</span>
              <span className="font-mono text-slate-300">
                {activeProject.codeGeneration?.generatedAt || 'Just now'}
              </span>
            </div>
          </div>
        </aside>

        {/* Monaco Code Panel */}
        <div className="lg:col-span-9 flex flex-col min-w-0">
          <div className="flex items-center justify-between border-b border-slate-800 bg-[#0A1022] px-4 py-2.5 text-xs">
            <div className="flex items-center gap-2 min-w-0">
              <FileCode2 className="h-4 w-4 text-violet-400 shrink-0" />
              <span className="font-mono font-medium text-slate-200 truncate">
                {activeFile?.path}
              </span>
            </div>
            <div className="flex items-center gap-3 text-[11px] text-slate-400 font-mono shrink-0">
              <span>{activeFile?.content.split('\n').length || 0} lines</span>
              <span className="uppercase">{activeFile?.language}</span>
            </div>
          </div>

          <div className="flex-1 min-h-[500px]">
            <Editor
              height="520px"
              language={activeFile?.language || 'python'}
              value={activeFile?.content || ''}
              theme={editorTheme}
              options={{
                readOnly: true,
                minimap: { enabled: false },
                fontSize: 13,
                fontFamily: 'JetBrains Mono, ui-monospace, monospace',
                lineNumbers: 'on',
                scrollBeyondLastLine: false,
                automaticLayout: true,
                padding: { top: 16, bottom: 16 },
                wordWrap: 'on',
              }}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
