import {BookOpen, Trash2} from 'lucide-react';
import {api} from '../api';
import type {FavoriteEntry} from '../types';

interface FavoritesViewProps {
  favorites: FavoriteEntry[];
  onOpenChapter: (bookId: number, chapterId: number) => void;
  onChanged: () => void;
}

export function FavoritesView({favorites, onOpenChapter, onChanged}: FavoritesViewProps) {
  async function handleRemove(id: number) {
    await api.removeFavorite(id);
    onChanged();
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="space-y-1">
        <h1 className="font-display text-3xl font-semibold tracking-tight text-slate-900">
          Favoris
        </h1>
        <p className="text-sm text-slate-600">
          Passages enregistrés dans la table SQLite <span className="font-mono text-xs">favorites</span> pour un accès direct au chapitre source.
        </p>
      </div>

      {favorites.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center text-sm text-slate-500">
          Aucun passage sauvegardé pour l&apos;instant. Utilisez « Ajouter aux favoris » depuis une recherche ou le lecteur.
        </div>
      ) : (
        <div className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
          {favorites.map((fav) => (
            <article key={fav.id} className="space-y-2.5 p-5">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="font-display text-lg font-semibold text-slate-900">{fav.book_title}</h2>
                <span className="font-mono text-xs text-slate-400 tabular-nums">
                  {fav.created_at.replace('T', ' ').slice(0, 16)}
                </span>
              </div>
              <div className="text-xs text-slate-500">
                {fav.book_authors || 'Auteur inconnu'} · {fav.chapter_title ? `Chapitre ${fav.chapter_order ?? ''} : ${fav.chapter_title}` : 'Chapitre'}
              </div>
              <blockquote className="max-w-3xl text-sm leading-relaxed text-slate-700">
                « {fav.passage} »
              </blockquote>
              <div className="flex items-center gap-2 pt-1">
                {fav.chapter_id && (
                  <button
                    type="button"
                    onClick={() => onOpenChapter(fav.book_id, fav.chapter_id!)}
                    className="inline-flex items-center gap-1.5 rounded-md bg-[#1F4E5F] px-3 py-1.5 text-xs font-medium whitespace-nowrap text-white hover:bg-[#173C4A]"
                  >
                    <BookOpen className="h-3.5 w-3.5" />
                    Ouvrir le chapitre
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void handleRemove(fav.id)}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-red-50 hover:text-red-700"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Supprimer
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
