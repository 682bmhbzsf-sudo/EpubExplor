import {execFile} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {promisify} from 'node:util';
import dotenv from 'dotenv';
import express, {type Request, type Response} from 'express';

dotenv.config();

const execFileAsync = promisify(execFile);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = path.resolve(__dirname, 'epub_explorer_v1');
const DATA_DIR = path.resolve(__dirname, 'data');
const SAMPLE_LIB_DIR = path.join(DATA_DIR, 'sample_library');
const UPLOADS_DIR = path.join(DATA_DIR, 'uploads');
const DB_PATH = path.join(DATA_DIR, 'library.db');
const BACKUP_TMP = path.join(DATA_DIR, 'library-backup.db');
const PORT = Number(process.env.PORT || 3000);

fs.mkdirSync(SAMPLE_LIB_DIR, {recursive: true});
fs.mkdirSync(UPLOADS_DIR, {recursive: true});

async function runCli(args: string[]): Promise<Record<string, unknown>> {
  const {stdout} = await execFileAsync(
    'python3',
    ['-m', 'epub_explorer.cli', '--db', DB_PATH, ...args],
    {
      cwd: PROJECT_ROOT,
      env: {...process.env, PYTHONPATH: PROJECT_ROOT, PYTHONIOENCODING: 'utf-8'},
      maxBuffer: 25 * 1024 * 1024,
      timeout: 30_000,
    },
  );
  const trimmed = stdout.trim();
  if (!trimmed) {
    return {};
  }
  return JSON.parse(trimmed) as Record<string, unknown>;
}

async function ensureBootstrapLibrary(): Promise<void> {
  const hasSamples = fs.existsSync(path.join(SAMPLE_LIB_DIR, 'Histoire'));
  if (!hasSamples) {
    await execFileAsync(
      'python3',
      [path.join(PROJECT_ROOT, 'sample_epubs_generator.py'), SAMPLE_LIB_DIR],
      {
        cwd: PROJECT_ROOT,
        env: {...process.env, PYTHONPATH: PROJECT_ROOT, PYTHONIOENCODING: 'utf-8'},
        timeout: 20_000,
      },
    );
  }
  if (!fs.existsSync(DB_PATH)) {
    await runCli(['scan', '--path', SAMPLE_LIB_DIR, '--volume-id', 'local-sample']);
  }
}

function listProjectFiles(baseDir: string, prefix = ''): Array<{path: string; size: number}> {
  const results: Array<{path: string; size: number}> = [];
  const entries = fs.readdirSync(baseDir, {withFileTypes: true}).sort((a, b) => a.name.localeCompare(b.name));
  for (const entry of entries) {
    if (entry.name === '__pycache__' || entry.name === '.venv' || entry.name.endsWith('.pyc')) {
      continue;
    }
    const full = path.join(baseDir, entry.name);
    const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
    if (entry.isDirectory()) {
      results.push(...listProjectFiles(full, rel));
    } else if (entry.isFile()) {
      const stat = fs.statSync(full);
      results.push({path: rel, size: stat.size});
    }
  }
  return results;
}

function sanitizeUploadFilename(name: string): string {
  const base = path.basename(name || 'livre.epub').replace(/[\x00-\x1f\x7f<>:"/\\|?*]+/g, '_').trim();
  if (!base.toLowerCase().endsWith('.epub')) {
    return `${base || 'livre'}.epub`;
  }
  return base;
}

async function startServer() {
  await ensureBootstrapLibrary();

  const app = express();
  app.use(express.json({limit: '25mb'}));

  // Stats et état général
  app.get('/api/stats', async (_req: Request, res: Response) => {
    try {
      const [stats, semantic, languages] = await Promise.all([
        runCli(['stats']),
        runCli(['semantic-status']),
        runCli(['languages']),
      ]);
      res.json({
        stats,
        semantic,
        languages: languages.languages ?? [],
        sampleLibraryDir: SAMPLE_LIB_DIR,
        uploadsDir: UPLOADS_DIR,
      });
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur stats'});
    }
  });

  // Recherche FTS5
  app.get('/api/search', async (req: Request, res: Response) => {
    try {
      const q = String(req.query.q ?? '').trim();
      const modeRaw = String(req.query.mode ?? 'all');
      const mode = ['all', 'exact', 'any', 'boolean'].includes(modeRaw) ? modeRaw : 'all';
      const page = Math.max(1, Number(req.query.page ?? 1) || 1);
      const pageSize = Math.min(50, Math.max(1, Number(req.query.pageSize ?? 20) || 20));
      const args = [
        'search',
        '--query',
        q,
        '--mode',
        mode,
        '--page',
        String(page),
        '--page-size',
        String(pageSize),
      ];
      if (req.query.bookId) {
        const bid = Number(req.query.bookId);
        if (Number.isInteger(bid) && bid > 0) {
          args.push('--book-id', String(bid));
        }
      }
      if (req.query.author) {
        args.push('--author', String(req.query.author));
      }
      if (req.query.title) {
        args.push('--title', String(req.query.title));
      }
      if (req.query.language) {
        args.push('--language', String(req.query.language));
      }
      const data = await runCli(args);
      res.json(data);
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur de recherche'});
    }
  });

  // Bibliothèque
  app.get('/api/books', async (req: Request, res: Response) => {
    try {
      const args = ['books'];
      if (req.query.title) args.push('--title', String(req.query.title));
      if (req.query.author) args.push('--author', String(req.query.author));
      if (req.query.language) args.push('--language', String(req.query.language));
      if (req.query.folder) args.push('--folder', String(req.query.folder));
      if (req.query.sort) args.push('--sort', String(req.query.sort));
      if (req.query.dir) args.push('--dir', String(req.query.dir));
      res.json(await runCli(args));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur bibliothèque'});
    }
  });

  app.get('/api/books/:id', async (req: Request, res: Response) => {
    try {
      const id = Number(req.params.id);
      if (!Number.isInteger(id) || id <= 0) {
        res.status(400).json({error: 'Identifiant invalide'});
        return;
      }
      res.json(await runCli(['book', '--id', String(id)]));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Livre introuvable'});
    }
  });

  app.post('/api/books/:id/reindex', async (req: Request, res: Response) => {
    try {
      const id = Number(req.params.id);
      if (!Number.isInteger(id) || id <= 0) {
        res.status(400).json({error: 'Identifiant invalide'});
        return;
      }
      res.json(await runCli(['reindex-book', '--id', String(id)]));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur réindexation'});
    }
  });

  app.delete('/api/books/:id', async (req: Request, res: Response) => {
    try {
      const id = Number(req.params.id);
      if (!Number.isInteger(id) || id <= 0) {
        res.status(400).json({error: 'Identifiant invalide'});
        return;
      }
      res.json(await runCli(['remove-book', '--id', String(id)]));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur suppression'});
    }
  });

  // Import réel d'un fichier EPUB depuis l'ordinateur de l'utilisateur
  app.post('/api/upload-epub', async (req: Request, res: Response) => {
    try {
      const {filename, contentBase64} = req.body ?? {};
      if (typeof contentBase64 !== 'string' || !contentBase64.length) {
        res.status(400).json({error: 'Contenu EPUB manquant.'});
        return;
      }
      const safeName = sanitizeUploadFilename(String(filename ?? 'livre.epub'));
      const buffer = Buffer.from(contentBase64, 'base64');
      if (buffer.length === 0 || buffer.length > 20 * 1024 * 1024) {
        res.status(400).json({error: 'Taille de fichier invalide (limite 20 Mio dans l’atelier web).'});
        return;
      }
      const destPath = path.join(UPLOADS_DIR, safeName);
      fs.writeFileSync(destPath, buffer);
      const result = await runCli(['index-file', '--path', destPath, '--volume-id', 'web-upload']);
      const outcome = String(result.outcome ?? '');
      if (!['indexed', 'updated', 'moved', 'duplicate', 'unchanged'].includes(outcome)) {
        fs.rmSync(destPath, {force: true});
        res.status(400).json({error: outcome || 'Fichier EPUB invalide ou protégé.'});
        return;
      }
      res.json(result);
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur lors de l’import EPUB'});
    }
  });

  // Lecteur EPUB sécurisé
  app.get('/api/reader/:bookId', async (req: Request, res: Response) => {
    try {
      const bookId = Number(req.params.bookId);
      if (!Number.isInteger(bookId) || bookId <= 0) {
        res.status(400).json({error: 'Identifiant livre invalide'});
        return;
      }
      const args = ['read-chapter', '--book-id', String(bookId)];
      if (req.query.chapterId) {
        const cid = Number(req.query.chapterId);
        if (Number.isInteger(cid) && cid > 0) args.push('--chapter-id', String(cid));
      }
      if (req.query.fontSize) {
        const fsVal = Math.min(32, Math.max(12, Number(req.query.fontSize) || 17));
        args.push('--font-size', String(fsVal));
      }
      if (req.query.theme) {
        const t = String(req.query.theme);
        if (['paper', 'sepia', 'dark'].includes(t)) args.push('--theme', t);
      }
      if (req.query.highlight) {
        args.push('--highlight', String(req.query.highlight));
      }
      if (req.query.layoutMode) {
        const lm = String(req.query.layoutMode);
        if (['auto', 'original', 'reflowable'].includes(lm)) args.push('--layout-mode', lm);
      }
      res.json(await runCli(args));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur lecture chapitre'});
    }
  });

  // Position de lecture
  app.post('/api/reading-position', async (req: Request, res: Response) => {
    try {
      const bookId = Number(req.body?.bookId);
      const chapterId = Number(req.body?.chapterId);
      const position = Number(req.body?.position ?? 0);
      if (!Number.isInteger(bookId) || !Number.isInteger(chapterId)) {
        res.status(400).json({error: 'Paramètres invalides'});
        return;
      }
      res.json(
        await runCli([
          'save-position',
          '--book-id',
          String(bookId),
          '--chapter-id',
          String(chapterId),
          '--position',
          String(Math.max(0, Math.min(1, Number.isFinite(position) ? position : 0))),
        ]),
      );
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur sauvegarde position'});
    }
  });

  // Volumes Linux & scans
  app.get('/api/volumes', async (_req: Request, res: Response) => {
    try {
      const [vols, scanHistory] = await Promise.all([runCli(['volumes']), runCli(['scan-history'])]);
      res.json({
        volumes: vols.volumes ?? [],
        scanHistory: scanHistory.history ?? [],
        managedFolders: [
          {label: 'Bibliothèque de démonstration', path: SAMPLE_LIB_DIR, volumeId: 'local-sample'},
          {label: 'Livres importés', path: UPLOADS_DIR, volumeId: 'web-upload'},
        ],
      });
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur détection volumes'});
    }
  });

  app.post('/api/scan', async (req: Request, res: Response) => {
    try {
      const target = String(req.body?.target ?? 'sample');
      const folder = target === 'uploads' ? UPLOADS_DIR : SAMPLE_LIB_DIR;
      const volId = target === 'uploads' ? 'web-upload' : 'local-sample';
      const summary = await runCli(['scan', '--path', folder, '--volume-id', volId]);
      res.json(summary);
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur scan'});
    }
  });

  app.get('/api/scan-errors', async (req: Request, res: Response) => {
    try {
      const args = ['scan-errors'];
      if (req.query.scanId) {
        const sid = Number(req.query.scanId);
        if (Number.isInteger(sid) && sid > 0) {
          args.push('--scan-id', String(sid));
        }
      }
      res.json(await runCli(args));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur lecture erreurs de scan'});
    }
  });

  // Favoris & historique
  app.get('/api/favorites', async (_req: Request, res: Response) => {
    try {
      res.json(await runCli(['favorites']));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur favoris'});
    }
  });

  app.post('/api/favorites', async (req: Request, res: Response) => {
    try {
      const bookId = Number(req.body?.bookId);
      const chapterId = Number(req.body?.chapterId ?? 0);
      const passage = String(req.body?.passage ?? '').trim();
      if (!Number.isInteger(bookId) || bookId <= 0 || !passage) {
        res.status(400).json({error: 'Favori invalide'});
        return;
      }
      res.json(
        await runCli([
          'add-favorite',
          '--book-id',
          String(bookId),
          '--chapter-id',
          String(Number.isInteger(chapterId) && chapterId > 0 ? chapterId : 0),
          '--passage',
          passage.slice(0, 1200),
        ]),
      );
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur ajout favori'});
    }
  });

  app.delete('/api/favorites/:id', async (req: Request, res: Response) => {
    try {
      const id = Number(req.params.id);
      if (!Number.isInteger(id) || id <= 0) {
        res.status(400).json({error: 'Identifiant invalide'});
        return;
      }
      res.json(await runCli(['remove-favorite', '--id', String(id)]));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur suppression favori'});
    }
  });

  app.get('/api/history', async (_req: Request, res: Response) => {
    try {
      res.json(await runCli(['history']));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur historique'});
    }
  });

  // Maintenance SQLite
  app.post('/api/maintenance/integrity', async (_req: Request, res: Response) => {
    try {
      res.json(await runCli(['integrity']));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur intégrité'});
    }
  });

  app.post('/api/maintenance/rebuild-fts', async (_req: Request, res: Response) => {
    try {
      res.json(await runCli(['rebuild-fts']));
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur reconstruction FTS5'});
    }
  });

  app.get('/api/download/backup', async (_req: Request, res: Response) => {
    try {
      await runCli(['backup', '--dest', BACKUP_TMP]);
      res.download(BACKUP_TMP, 'epub-explorer-library-backup.db');
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur sauvegarde'});
    }
  });

  // Inspection & téléchargement du projet Debian 13 complet
  app.get('/api/project/files', (_req: Request, res: Response) => {
    try {
      res.json({files: listProjectFiles(PROJECT_ROOT)});
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur lecture projet'});
    }
  });

  app.get('/api/project/file', (req: Request, res: Response) => {
    try {
      const rel = String(req.query.path ?? '');
      if (!rel || rel.includes('..') || path.isAbsolute(rel)) {
        res.status(400).json({error: 'Chemin refusé'});
        return;
      }
      const target = path.resolve(PROJECT_ROOT, rel);
      if (!target.startsWith(PROJECT_ROOT + path.sep) || !fs.existsSync(target) || !fs.statSync(target).isFile()) {
        res.status(404).json({error: 'Fichier introuvable'});
        return;
      }
      res.json({path: rel, content: fs.readFileSync(target, 'utf-8')});
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur lecture fichier'});
    }
  });

  app.get('/api/download/project', async (_req: Request, res: Response) => {
    try {
      const archivePath = path.join(DATA_DIR, 'epub-explorer-v1-debian13.tar.gz');
      await execFileAsync(
        'tar',
        [
          '-czf',
          archivePath,
          '--exclude=__pycache__',
          '--exclude=*.pyc',
          '--exclude=.venv',
          '-C',
          __dirname,
          'epub_explorer_v1',
        ],
        {timeout: 20_000},
      );
      res.download(archivePath, 'epub-explorer-v1-debian13.tar.gz');
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur archive'});
    }
  });

  // Release 1.0.0 (.deb Debian 13 + SHA256SUMS)
  const RELEASE_DIR = path.resolve(__dirname, 'releases', 'v1.0.0');
  const DEB_FILENAME = 'epub-explorer_1.0.0_all.deb';
  const DEB_PATH = path.join(RELEASE_DIR, DEB_FILENAME);
  const SHA_PATH = path.join(RELEASE_DIR, 'SHA256SUMS');

  app.get('/api/release', (_req: Request, res: Response) => {
    try {
      const debExists = fs.existsSync(DEB_PATH);
      const debSize = debExists ? fs.statSync(DEB_PATH).size : 0;
      const shaContent = fs.existsSync(SHA_PATH) ? fs.readFileSync(SHA_PATH, 'utf-8').trim() : '';
      const sha256 = shaContent ? shaContent.split(/\s+/)[0] : '';
      res.json({
        version: '1.0.0',
        filename: DEB_FILENAME,
        available: debExists,
        sizeBytes: debSize,
        sha256,
        architecture: 'all',
        target: 'Debian 13 (Trixie)',
      });
    } catch (err) {
      res.status(500).json({error: err instanceof Error ? err.message : 'Erreur release'});
    }
  });

  app.get('/api/download/deb', (_req: Request, res: Response) => {
    if (!fs.existsSync(DEB_PATH)) {
      res.status(404).json({error: 'Paquet .deb introuvable.'});
      return;
    }
    res.download(DEB_PATH, DEB_FILENAME);
  });

  app.get('/api/download/checksums', (_req: Request, res: Response) => {
    if (!fs.existsSync(SHA_PATH)) {
      res.status(404).json({error: 'Fichier SHA256SUMS introuvable.'});
      return;
    }
    res.download(SHA_PATH, 'SHA256SUMS');
  });

  // Exécution réelle des tests unitaires Python
  app.post('/api/tests/run', async (_req: Request, res: Response) => {
    const start = Date.now();
    try {
      const {stdout, stderr} = await execFileAsync(
        'python3',
        ['-m', 'unittest', 'discover', '-s', 'tests', '-v'],
        {
          cwd: PROJECT_ROOT,
          env: {...process.env, PYTHONPATH: PROJECT_ROOT, PYTHONIOENCODING: 'utf-8'},
          timeout: 30_000,
        },
      );
      res.json({
        ok: true,
        elapsedMs: Date.now() - start,
        output: [stdout, stderr].filter(Boolean).join('\n').trim(),
      });
    } catch (err) {
      const anyErr = err as {stdout?: string; stderr?: string; message?: string};
      res.json({
        ok: false,
        elapsedMs: Date.now() - start,
        output: [anyErr.stdout, anyErr.stderr, anyErr.message].filter(Boolean).join('\n').trim(),
      });
    }
  });

  // Middleware Vite en développement / fichiers statiques en production
  if (process.env.NODE_ENV !== 'production') {
    const {createServer: createViteServer} = await import('vite');
    const vite = await createViteServer({
      server: {middlewareMode: true},
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`EPUB Explorer studio actif sur http://localhost:${PORT}`);
  });
}

startServer().catch((err) => {
  console.error('Échec démarrage serveur :', err);
  process.exit(1);
});
