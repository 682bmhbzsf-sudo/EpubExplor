import {BookOpen} from 'lucide-react';
import type {ReadingHistoryEntry} from '../types';

interface HistoryViewProps {
  history: ReadingHistoryEntry[];
  onResume: (bookId: number, chapterId: number) => void;
}

export function HistoryView({history, onResume}: HistoryViewProps) {
  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="space-y-1">
        <h1 className="font-display text-3xl font-semibold tracking-tight text-slate-900">
          Historique de lecture
        </h1>
        <p className="text-sm text-slate-600">
          Derniers ouvrages ouverts et reprise directe au dernier chapitre consulté (stockage persistant SQLite).
        </p>
      </div>

      {history.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center text-sm text-slate-500">
          Aucun livre ouvert pour le moment.
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-medium text-slate-500">
                <th className="px-4 py-3">Livre</th>
                <th className="px-4 py-3">Dernier chapitre</th>
                <th className="px-4 py-3">Ouvert le</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {history.map((item) => (
                <tr key={item.id}>
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">
                      {item.book_title}
                      {item.is_finished ? (
                        <span className="ml-2 text-[11px] font-normal text-emerald-700">Terminé</span>
                      ) : null}
                    </div>
                    <div className="text-xs text-slate-500">{item.book_authors || 'Auteur inconnu'}</div>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-700">
                    {item.chapter_title ? `${item.chapter_order ?? ''}. ${item.chapter_title}` : '—'}
                    {!item.is_finished && item.reading_position > 0 ? (
                      <span className="ml-2 font-mono text-[11px] text-slate-400 tabular-nums">
                        ({Math.round(item.reading_position * 100)} %)
                      </span>
                    ) : null}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-500 tabular-nums">
                    {item.last_opened.replace('T', ' ').slice(0, 19)}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <button
                      type="button"
                      onClick={() => onResume(item.book_id, item.chapter_id ?? 0)}
                      className="inline-flex items-center gap-1.5 rounded-md bg-[#1F4E5F] px-3 py-1.5 text-xs font-medium whitespace-nowrap text-white hover:bg-[#173C4A]"
                    >
                      <BookOpen className="h-3.5 w-3.5" />
                      Reprendre
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
