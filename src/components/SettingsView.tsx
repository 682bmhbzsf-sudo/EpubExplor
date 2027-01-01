import {useEffect, useState} from 'react';
import {Download, Play, RefreshCw, ShieldCheck, FileCode} from 'lucide-react';
import {api} from '../api';
import type {StatsResponse} from '../types';

interface SettingsViewProps {
  statsData: StatsResponse | null;
  onRefreshStats: () => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} o`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} Kio`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} Mio`;
}

export function SettingsView({statsData, onRefreshStats}: SettingsViewProps) {
  const [maintenanceMsg, setMaintenanceMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<Array<{path: string; size: number}>>([]);
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [fileContent, setFileContent] = useState<string>('');
  const [testResult, setTestResult] = useState<{ok: boolean; elapsedMs: number; output: string} | null>(null);
  const [runningTests, setRunningTests] = useState(false);
  const [runningSemantic, setRunningSemantic] = useState(false);
  const [release, setRelease] = useState<{
    version: string;
    filename: string;
    available: boolean;
    sizeBytes: number;
    sha256: string;
    architecture: string;
    target: string;
  } | null>(null);

  useEffect(() => {
    void fetch('/api/release')
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => setRelease(data))
      .catch(() => setRelease(null));
    void api.listProjectFiles().then((res) => {
      setFiles(res.files);
      if (res.files.length > 0 && !selectedFile) {
        const defaultFile = res.files.find((f) => f.path === 'README.md')?.path ?? res.files[0].path;
        setSelectedFile(defaultFile);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedFile) return;
    void api.getProjectFile(selectedFile).then((res) => setFileContent(res.content));
  }, [selectedFile]);

  async function handleIntegrity() {
    setError(null);
    setMaintenanceMsg(null);
    try {
      const res = await api.checkIntegrity();
      setMaintenanceMsg(`PRAGMA integrity_check : ${res.result} (${res.ok ? 'base valide' : 'anomalie détectée'}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur contrôle intégrité.');
    }
  }

  async function handleRebuildFts() {
    setError(null);
    setMaintenanceMsg(null);
    try {
      const res = await api.rebuildFts();
      setMaintenanceMsg(`Index FTS5 reconstruit : ${res.reindexed_chapters} chapitre(s) réindexé(s).`);
      onRefreshStats();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur reconstruction FTS5.');
    }
  }

  async function handleIndexSemantic() {
    setError(null);
    setMaintenanceMsg(null);
    setRunningSemantic(true);
    try {
      const res = await api.indexSemantic(16);
      if (!res.ok) {
        setError(res.error ?? 'Moteur sémantique indisponible sur cet environnement.');
      } else {
        setMaintenanceMsg(
          `Indexation sémantique terminée : ${res.indexed_now ?? 0} chapitre(s) ajouté(s) (${res.indexed_chapters ?? 0}/${res.total_chapters ?? 0}).`,
        );
        onRefreshStats();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur indexation sémantique.');
    } finally {
      setRunningSemantic(false);
    }
  }

  async function handleRebuildSemantic() {
    setError(null);
    setMaintenanceMsg(null);
    setRunningSemantic(true);
    try {
      const res = await api.rebuildSemantic(16);
      if (!res.ok) {
        setError(res.error ?? 'Moteur sémantique indisponible sur cet environnement.');
      } else {
        setMaintenanceMsg(
          `Index vectoriel reconstruit : ${res.cleared_previous ?? 0} supprimé(s), ${res.indexed_now ?? 0} réindexé(s).`,
        );
        onRefreshStats();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur reconstruction sémantique.');
    } finally {
      setRunningSemantic(false);
    }
  }

  async function handleRunTests() {
    setRunningTests(true);
    try {
      setTestResult(await api.runTests());
    } catch (err) {
      setTestResult({
        ok: false,
        elapsedMs: 0,
        output: err instanceof Error ? err.message : 'Impossible d’exécuter unittest.',
      });
    } finally {
      setRunningTests(false);
    }
  }

  const s = statsData?.stats;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-display text-3xl font-semibold tracking-tight text-slate-900">
            Paramètres et livrable Debian 13
          </h1>
          <p className="text-sm text-slate-600">
            Maintenance de la base SQLite, tests automatisés unittest et téléchargement de la release Debian 1.0.4.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a
            href="/api/download/deb"
            className="inline-flex items-center gap-2 rounded-lg bg-[#1F5C70] px-4 py-2 text-sm font-medium whitespace-nowrap text-white transition-colors hover:bg-[#184A5B]"
          >
            <Download className="h-4 w-4" />
            Télécharger le .deb (1.0.0)
          </a>
          <a
            href="/api/download/project"
            className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium whitespace-nowrap text-slate-700 transition-colors hover:bg-slate-50"
          >
            <Download className="h-4 w-4" />
            Sources (.tar.gz)
          </a>
        </div>
      </div>

      {release?.available && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">Release {release.version} — Paquet Debian</h2>
            <div className="text-xs text-slate-500 tabular-nums">
              {release.target} · Architecture {release.architecture} · {formatBytes(release.sizeBytes)}
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-100 bg-slate-50 px-3.5 py-2.5">
            <div className="min-w-0">
              <div className="font-mono text-xs font-medium text-slate-900">{release.filename}</div>
              {release.sha256 && (
                <div className="truncate font-mono text-[11px] text-slate-500" title={release.sha256}>
                  SHA-256 : {release.sha256}
                </div>
              )}
            </div>
            <a
              href="/api/download/checksums"
              className="shrink-0 text-xs font-medium whitespace-nowrap text-[#1F5C70] underline-offset-2 hover:underline"
            >
              SHA256SUMS
            </a>
          </div>
          <pre className="overflow-x-auto rounded-lg bg-slate-950 px-4 py-3 font-mono text-xs text-slate-100">
{`sudo apt install ./${release.filename}
epub-explorer-setup
epub-explorer`}
          </pre>
        </section>
      )}

      {maintenanceMsg && (
        <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm text-slate-800">
          {maintenanceMsg}
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
        <h2 className="text-sm font-semibold text-slate-900">Base de données SQLite et FTS5</h2>
        {s && (
          <div className="grid grid-cols-2 gap-4 border-b border-slate-100 pb-4 sm:grid-cols-4">
            <div>
              <div className="text-xs text-slate-500">Livres indexés</div>
              <div className="mt-0.5 font-mono text-xl font-semibold text-slate-900 tabular-nums">{s.books_count}</div>
            </div>
            <div>
              <div className="text-xs text-slate-500">Chapitres</div>
              <div className="mt-0.5 font-mono text-xl font-semibold text-slate-900 tabular-nums">{s.chapters_count}</div>
            </div>
            <div>
              <div className="text-xs text-slate-500">Mots indexés</div>
              <div className="mt-0.5 font-mono text-xl font-semibold text-slate-900 tabular-nums">
                {s.total_words.toLocaleString('fr-FR')}
              </div>
            </div>
            <div>
              <div className="text-xs text-slate-500">Taille base / SQLite</div>
              <div className="mt-0.5 font-mono text-sm font-semibold text-slate-900 tabular-nums">
                {formatBytes(s.db_size_bytes)} · {s.sqlite_version}
              </div>
            </div>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void handleIntegrity()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
          >
            <ShieldCheck className="h-4 w-4" />
            Vérifier l&apos;intégrité
          </button>
          <button
            type="button"
            onClick={() => void handleRebuildFts()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" />
            Reconstruire l&apos;index FTS5
          </button>
          <a
            href="/api/download/backup"
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-4 w-4" />
            Sauvegarder la base (.db)
          </a>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-900">Recherche sémantique locale (optionnelle)</h2>
          <span className="text-xs font-medium text-slate-600">
            {statsData?.semantic.available ? 'Active' : 'Inactive (repli FTS5)'}
          </span>
        </div>
        <p className="text-sm text-slate-600">
          {statsData?.semantic.description ??
            'Moteur sémantique local optionnel basé sur sentence-transformers (aucun téléchargement automatique).'}
        </p>
        {statsData?.semantic.index_stats && (
          <div className="grid grid-cols-2 gap-4 border-y border-slate-100 py-3 text-xs sm:grid-cols-3">
            <div>
              <div className="text-slate-500">Chapitres vectorisés</div>
              <div className="mt-0.5 font-mono text-sm font-semibold text-slate-900 tabular-nums">
                {statsData.semantic.index_stats.indexed_chapters} / {statsData.semantic.index_stats.total_chapters}
              </div>
            </div>
            <div>
              <div className="text-slate-500">Modèle configuré</div>
              <div className="mt-0.5 truncate font-mono text-[11px] font-medium text-slate-900" title={statsData.semantic.model_name}>
                {statsData.semantic.model_name || '—'}
              </div>
            </div>
            <div>
              <div className="text-slate-500">Mode hors ligne</div>
              <div className="mt-0.5 font-medium text-slate-900">
                {statsData.semantic.local_only_default !== false ? 'local_files_only=True' : 'Réseau autorisé'}
              </div>
            </div>
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={runningSemantic || !statsData?.semantic.available}
            onClick={() => void handleIndexSemantic()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            Indexer par lots
          </button>
          <button
            type="button"
            disabled={runningSemantic || !statsData?.semantic.available}
            onClick={() => void handleRebuildSemantic()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Reconstruire l&apos;index vectoriel
          </button>
        </div>
        {statsData?.semantic.recommended_models && statsData.semantic.recommended_models.length > 0 && (
          <div className="space-y-1 text-xs text-slate-500">
            <div className="font-medium text-slate-700">Modèles multilingues recommandés (Debian 13) :</div>
            <ul className="space-y-0.5">
              {statsData.semantic.recommended_models.map((m) => (
                <li key={m.id} className="font-mono text-[11px]">
                  {m.id} — {m.dimension} dim, ~{m.size_approx} ({m.note})
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Suite de tests automatisés Python (unittest)</h2>
            <p className="text-xs text-slate-500">
              Couvre détection, accents, métadonnées, ordre spine, EPUB corrompus, DRM, path traversal, doublons, indexation incrémentale, FTS5 et lecture sécurisée.
            </p>
          </div>
          <button
            type="button"
            disabled={runningTests}
            onClick={() => void handleRunTests()}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#1F5C70] px-3.5 py-2 text-xs font-medium whitespace-nowrap text-white hover:bg-[#184A5B] disabled:opacity-60"
          >
            <Play className="h-3.5 w-3.5" />
            {runningTests ? 'Exécution…' : 'Lancer les tests'}
          </button>
        </div>

        {testResult && (
          <div className="space-y-2">
            <div className={`text-xs font-medium ${testResult.ok ? 'text-emerald-700' : 'text-red-700'}`}>
              {testResult.ok ? 'Succès' : 'Échec'} · {testResult.elapsedMs} ms
            </div>
            <pre className="max-h-64 overflow-auto rounded-lg border border-slate-200 bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-100">
              {testResult.output}
            </pre>
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-3">
          <h2 className="text-sm font-semibold text-slate-900">Code source du projet Python / PySide6</h2>
          <p className="text-xs text-slate-500">
            {files.length} fichiers prêts pour Debian 13 (scripts d&apos;installation venv, lancement, sauvegarde et documentation inclus).
          </p>
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-[270px_1fr]">
          <nav className="max-h-[460px] overflow-y-auto border-b border-slate-200 p-2 lg:border-r lg:border-b-0">
            {files.map((f) => (
              <button
                key={f.path}
                type="button"
                onClick={() => setSelectedFile(f.path)}
                className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left font-mono text-[11px] transition-colors ${
                  selectedFile === f.path
                    ? 'bg-[#1F5C70]/10 font-medium text-[#1F5C70]'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                <FileCode className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                <span className="truncate">{f.path}</span>
              </button>
            ))}
          </nav>
          <div className="max-h-[460px] overflow-auto bg-slate-950 p-4">
            <pre className="font-mono text-xs leading-relaxed text-slate-100">{fileContent}</pre>
          </div>
        </div>
      </section>
    </div>
  );
}
