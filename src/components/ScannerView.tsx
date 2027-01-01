import {useEffect, useState} from 'react';
import {HardDrive, RefreshCw, Play, Copy, Check, X} from 'lucide-react';
import {api} from '../api';
import type {ResumableScanEntry, ScanErrorEntry, ScanHistoryEntry, VolumeInfo} from '../types';

interface ScannerViewProps {
  onIndexUpdated: () => void;
}

function formatGb(bytes: number | null): string {
  if (!bytes) return '—';
  return `${(bytes / (1024 ** 3)).toFixed(1)} Gio`;
}

interface LastScanResult {
  discovered: number;
  indexed: number;
  unchanged: number;
  duplicate: number;
  preserved: number;
  pendingQueue: number;
  errors: number;
  status: string;
  scanId?: number;
  errorDetails: ScanErrorEntry[];
}

function scanStatusLabel(status: string): string {
  switch (status) {
    case 'completed':
      return 'Terminé';
    case 'partial':
      return 'Partiel (inaccessibles préservés)';
    case 'failed':
      return 'Échoué (racine inaccessible)';
    case 'cancelled':
      return 'Annulé';
    default:
      return status;
  }
}

export function ScannerView({onIndexUpdated}: ScannerViewProps) {
  const [volumes, setVolumes] = useState<VolumeInfo[]>([]);
  const [history, setHistory] = useState<ScanHistoryEntry[]>([]);
  const [resumableScans, setResumableScans] = useState<ResumableScanEntry[]>([]);
  const [folders, setFolders] = useState<Array<{label: string; path: string; volumeId: string}>>([]);
  const [batchSize, setBatchSize] = useState<number>(25);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState<string | null>(null);
  const [resumingId, setResumingId] = useState<number | null>(null);
  const [lastResult, setLastResult] = useState<LastScanResult | null>(null);
  const [activeErrors, setActiveErrors] = useState<ScanErrorEntry[] | null>(null);
  const [activeErrorsTitle, setActiveErrorsTitle] = useState('');
  const [copiedPath, setCopiedPath] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getVolumes();
      setVolumes(data.volumes);
      setHistory(data.scanHistory);
      setResumableScans(data.resumableScans ?? []);
      setFolders(data.managedFolders);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors de la détection des volumes.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function triggerScan(target: 'sample' | 'uploads') {
    setScanning(target);
    setLastResult(null);
    setError(null);
    try {
      const summary = await api.runScan(target, batchSize);
      setLastResult({
        discovered: summary.discovered_count,
        indexed: summary.indexed_count,
        unchanged: summary.unchanged_count,
        duplicate: summary.duplicate_count,
        preserved: summary.preserved_count ?? 0,
        pendingQueue: summary.pending_queue_count ?? 0,
        errors: summary.error_count,
        status: summary.status,
        scanId: summary.scan_history_id,
        errorDetails: summary.error_details ?? [],
      });
      await load();
      onIndexUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur pendant le scan.');
    } finally {
      setScanning(null);
    }
  }

  async function handleResumeScan(scanId: number) {
    setResumingId(scanId);
    setError(null);
    try {
      const summary = await api.resumeScan(scanId, batchSize);
      setLastResult({
        discovered: summary.discovered_count,
        indexed: summary.indexed_count,
        unchanged: summary.unchanged_count,
        duplicate: 0,
        preserved: 0,
        pendingQueue: summary.pending_queue_count ?? 0,
        errors: summary.error_count,
        status: summary.status,
        scanId,
        errorDetails: [],
      });
      await load();
      onIndexUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors de la reprise du scan.');
    } finally {
      setResumingId(null);
    }
  }

  async function openErrorsForScan(scanId?: number, inlineDetails?: ScanErrorEntry[], label = 'Erreurs d’indexation') {
    if (inlineDetails && inlineDetails.length > 0) {
      setActiveErrorsTitle(label);
      setActiveErrors(inlineDetails);
      return;
    }
    try {
      const res = await api.getScanErrors(scanId);
      setActiveErrorsTitle(label);
      setActiveErrors(res.errors);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Impossible de charger les erreurs du scan.');
    }
  }

  async function copyPath(path: string) {
    try {
      await navigator.clipboard.writeText(path);
      setCopiedPath(path);
      window.setTimeout(() => setCopiedPath(null), 1500);
    } catch {
      // Clipboard indisponible
    }
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-display text-3xl font-semibold tracking-tight text-slate-900">
            Disques et indexation
          </h1>
          <p className="text-sm text-slate-600">
            Volumes Linux détectés via le module <span className="font-mono text-xs">volume_scanner.py</span> et historique des analyses SQLite.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className="h-4 w-4" />
          Actualiser
        </button>
      </div>

      {lastResult && (
        <div
          className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3 text-sm ${
            lastResult.status === 'failed'
              ? 'border-red-200 bg-red-50 text-red-900'
              : lastResult.status === 'partial'
                ? 'border-amber-200 bg-amber-50 text-amber-900'
                : 'border-slate-200 bg-white text-slate-800'
          }`}
        >
          <div className="tabular-nums">
            <span className="font-semibold">{scanStatusLabel(lastResult.status)}</span> : {lastResult.discovered} détecté(s) ·{' '}
            {lastResult.indexed} indexé(s) · {lastResult.unchanged} inchangé(s) · {lastResult.duplicate} doublon(s)
            {lastResult.preserved > 0 ? ` · ${lastResult.preserved} préservé(s)` : ''}
            {lastResult.pendingQueue > 0 ? ` · ${lastResult.pendingQueue} en file d’attente` : ''} ·{' '}
            {lastResult.errors > 0 ? (
              <button
                type="button"
                onClick={() =>
                  void openErrorsForScan(
                    lastResult.scanId,
                    lastResult.errorDetails,
                    `Erreurs du dernier scan (${lastResult.errors})`,
                  )
                }
                className="font-semibold text-red-700 underline underline-offset-2 hover:text-red-800"
              >
                {lastResult.errors} erreur(s)
              </button>
            ) : (
              <span>0 erreur</span>
            )}
            .
          </div>
          {lastResult.errors > 0 && (
            <button
              type="button"
              onClick={() =>
                void openErrorsForScan(
                  lastResult.scanId,
                  lastResult.errorDetails,
                  `Erreurs du dernier scan (${lastResult.errors})`,
                )
              }
              className="rounded-md border border-red-200 bg-red-50 px-3 py-1 text-xs font-medium whitespace-nowrap text-red-700 hover:bg-red-100"
            >
              Voir les erreurs
            </button>
          )}
        </div>
      )}

      {activeErrors && (
        <section className="rounded-xl border border-red-200 bg-white overflow-hidden">
          <div className="flex items-center justify-between border-b border-red-100 bg-red-50/70 px-4 py-3">
            <h2 className="text-sm font-semibold text-red-900">{activeErrorsTitle}</h2>
            <button
              type="button"
              onClick={() => setActiveErrors(null)}
              className="rounded p-1 text-red-700 hover:bg-red-100"
              aria-label="Fermer les erreurs"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          {activeErrors.length === 0 ? (
            <div className="px-4 py-6 text-sm text-slate-500">
              Aucun détail enregistré pour ce scan.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {activeErrors.map((err, i) => (
                <div key={`${err.file_path}-${i}`} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3">
                  <div className="min-w-0 space-y-1">
                    <div className="text-xs font-semibold text-red-700">
                      {err.stage === 'crawling' ? 'Parcours' : 'Extraction'} · {err.message}
                    </div>
                    <div className="break-all font-mono text-xs text-slate-600">{err.file_path}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => void copyPath(err.file_path)}
                    className="inline-flex shrink-0 items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
                  >
                    {copiedPath === err.file_path ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                    {copiedPath === err.file_path ? 'Copié' : 'Copier le chemin'}
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {resumableScans.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-sm font-semibold text-amber-900">Scans interrompus reprenables (file persistante)</h2>
          <div className="divide-y divide-amber-100 rounded-xl border border-amber-200 bg-amber-50/40">
            {resumableScans.map((scan) => (
              <div key={scan.id} className="flex flex-wrap items-center justify-between gap-4 p-4">
                <div className="min-w-0 space-y-0.5">
                  <div className="truncate font-mono text-xs font-medium text-slate-900">{scan.volume_path}</div>
                  <div className="text-xs text-slate-600 tabular-nums">
                    Scan #{scan.id} · {scan.done_count} traité(s) · {scan.pending_count} restant(s) en file
                    {scan.queue_error_count > 0 ? ` · ${scan.queue_error_count} erreur(s)` : ''}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={resumingId !== null || scanning !== null}
                  onClick={() => void handleResumeScan(scan.id)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#1F5C70] px-3.5 py-2 text-xs font-medium whitespace-nowrap text-white hover:bg-[#184A5B] disabled:opacity-60"
                >
                  <Play className="h-3.5 w-3.5" />
                  {resumingId === scan.id ? 'Reprise…' : 'Reprendre'}
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-slate-900">Dossiers indexables dans l&apos;atelier</h2>
          <label className="inline-flex items-center gap-2 text-xs text-slate-600">
            <span>Taille de lot</span>
            <select
              value={batchSize}
              onChange={(e) => setBatchSize(Number(e.target.value))}
              className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-800 focus:border-[#1F5C70] focus:outline-none"
            >
              {[10, 25, 50, 100].map((size) => (
                <option key={size} value={size}>
                  {size} fichiers / lot
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
          {folders.map((folder) => {
            const targetKey = folder.volumeId === 'web-upload' ? 'uploads' : 'sample';
            return (
              <div key={folder.volumeId} className="flex flex-wrap items-center justify-between gap-4 p-4">
                <div className="min-w-0">
                  <div className="text-sm font-medium text-slate-900">{folder.label}</div>
                  <div className="truncate font-mono text-xs text-slate-500">{folder.path}</div>
                </div>
                <button
                  type="button"
                  disabled={scanning !== null}
                  onClick={() => void triggerScan(targetKey)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#1F5C70] px-3.5 py-2 text-xs font-medium whitespace-nowrap text-white hover:bg-[#184A5B] disabled:opacity-60"
                >
                  <Play className="h-3.5 w-3.5" />
                  {scanning === targetKey ? 'Analyse en cours…' : 'Lancer le scan incrémental'}
                </button>
              </div>
            );
          })}
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-slate-900">Volumes montés détectés sur le système</h2>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-medium text-slate-500">
                <th className="px-4 py-3">Volume</th>
                <th className="px-4 py-3">Point de montage</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3">État</th>
                <th className="px-4 py-3 text-right">Libre / Total</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-sm text-slate-500">
                    Détection des volumes…
                  </td>
                </tr>
              )}
              {!loading &&
                volumes.map((v) => (
                  <tr key={v.volume_id}>
                    <td className="px-4 py-3 font-medium text-slate-900">
                      <span className="inline-flex items-center gap-2">
                        <HardDrive className="h-4 w-4 text-slate-400" />
                        {v.label}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-600">{v.mount_point}</td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {v.is_external ? 'Externe' : 'Interne'} · {v.fs_type}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-700">
                      {v.accessible ? 'Accessible' : 'Inaccessible'}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs text-slate-600 tabular-nums">
                      {formatGb(v.free_bytes)} / {formatGb(v.total_bytes)}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-slate-500">
          Sur votre poste Debian 13 (version PySide6), ce même scanner détecte automatiquement vos disques internes et externes (<span className="font-mono">/media</span>, <span className="font-mono">/mnt</span>, <span className="font-mono">lsblk</span>) avec pause et reprise en arrière-plan.
        </p>
      </section>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-slate-900">Historique des scans</h2>
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 font-medium text-slate-500">
                <th className="px-4 py-2.5">Date</th>
                <th className="px-4 py-2.5">Dossier</th>
                <th className="px-4 py-2.5 text-right">Détectés</th>
                <th className="px-4 py-2.5 text-right">Indexés</th>
                <th className="px-4 py-2.5 text-right">Erreurs</th>
                <th className="px-4 py-2.5">Statut</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {history.map((h) => (
                <tr key={h.id}>
                  <td className="px-4 py-2.5 font-mono text-slate-600 tabular-nums">
                    {h.started_at.replace('T', ' ').slice(0, 19)}
                  </td>
                  <td className="max-w-xs truncate px-4 py-2.5 font-mono text-slate-600">{h.volume_path}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">{h.discovered_count}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">{h.indexed_count}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                    {h.error_count > 0 ? (
                      <button
                        type="button"
                        onClick={() =>
                          void openErrorsForScan(
                            h.id,
                            undefined,
                            `Erreurs du scan #${h.id} (${h.error_count})`,
                          )
                        }
                        className="font-semibold text-red-700 underline underline-offset-2 hover:text-red-800"
                      >
                        {h.error_count}
                      </button>
                    ) : (
                      h.error_count
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-slate-700">{scanStatusLabel(h.status)}</td>
                </tr>
              ))}
              {history.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-slate-500">
                    Aucun scan enregistré.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
