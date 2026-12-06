import 'dart:convert';
import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import '../../core/models.dart';

class DatabaseService {
  late Database db;
  Future<void> open({String? path}) async {
    // 桌面预览用 FFI SQLite；手机端继续走系统 SQLite 插件。
    if (Platform.isWindows || Platform.isLinux) {
      sqfliteFfiInit();
      databaseFactory = databaseFactoryFfi;
    }
    db = await openDatabase(
      path ?? p.join(await getDatabasesPath(), 'miaoban.db'),
      version: 3,
      onCreate: (db, version) async {
        await db.execute(
          '''CREATE TABLE media(id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL, path TEXT UNIQUE NOT NULL, kind TEXT NOT NULL,
        created_at INTEGER NOT NULL, bytes INTEGER NOT NULL, duration_ms INTEGER NOT NULL,
        width INTEGER, height INTEGER, fps REAL, favorite INTEGER NOT NULL DEFAULT 0, category TEXT,
        remote_id TEXT)''',
        );
        await db.execute(
          'CREATE INDEX media_created ON media(created_at DESC)',
        );
        await db.execute(
          'CREATE INDEX media_remote ON media(remote_id)',
        );
        await db.execute(
          '''CREATE TABLE todos(id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL, note TEXT NOT NULL, created_at INTEGER NOT NULL,
        due_at INTEGER, done INTEGER NOT NULL, reminder INTEGER NOT NULL)''',
        );
        await db.execute(
          'CREATE TABLE reports(id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL)',
        );
        await db.execute(
          '''CREATE TABLE accounts(phone TEXT PRIMARY KEY, salt TEXT NOT NULL,
        hash TEXT NOT NULL, created_at INTEGER NOT NULL)''',
        );
      },
      onUpgrade: (db, oldVersion, newVersion) async {
        if (oldVersion < 2) {
          await db.execute(
            '''CREATE TABLE accounts(phone TEXT PRIMARY KEY, salt TEXT NOT NULL,
          hash TEXT NOT NULL, created_at INTEGER NOT NULL)''',
          );
        }
        if (oldVersion < 3) {
          await db.execute('ALTER TABLE media ADD COLUMN remote_id TEXT');
          await db.execute(
            'CREATE INDEX IF NOT EXISTS media_remote ON media(remote_id)',
          );
        }
      },
    );
  }

  Future<int> addMedia(MediaEntry entry) =>
      db.insert('media', entry.toMap()..remove('id'));

  /// 已从后端同步的媒体 ID，供同步流程跳过重复下载。
  Future<Set<String>> remoteMediaIds() async {
    final rows = await db.query(
      'media',
      columns: ['remote_id'],
      where: 'remote_id IS NOT NULL',
    );
    return {for (final r in rows) r['remote_id'] as String};
  }

  /// 插入服务端媒体并记录 [remoteId]，保证重复同步不会新增副本。
  Future<int> addRemoteMedia(MediaEntry entry, String remoteId) =>
      db.insert('media', {
        ...entry.toMap()..remove('id'),
        'remote_id': remoteId,
      });
  Future<List<MediaEntry>> media({String query = ''}) async => (await db.query(
    'media',
    where: query.isEmpty
        ? null
        : "title LIKE ? ESCAPE '\\' OR category LIKE ? ESCAPE '\\'",
    whereArgs: query.isEmpty ? null : [_like(query), _like(query)],
    orderBy: 'created_at DESC, id DESC',
  )).map(MediaEntry.fromMap).toList();
  String _like(String q) =>
      '%${q.replaceAll('\\', '\\\\').replaceAll('%', '\\%').replaceAll('_', '\\_')}%';
  Future<void> updateMedia(int id, Map<String, Object?> values) async {
    await db.update('media', values, where: 'id = ?', whereArgs: [id]);
  }

  Future<void> deleteMedia(int id) async {
    await db.delete('media', where: 'id = ?', whereArgs: [id]);
  }

  Future<List<Todo>> todos({String query = ''}) async => (await db.query(
    'todos',
    where: query.isEmpty
        ? null
        : "title LIKE ? ESCAPE '\\' OR note LIKE ? ESCAPE '\\'",
    whereArgs: query.isEmpty ? null : [_like(query), _like(query)],
    orderBy: 'done ASC, due_at IS NULL, due_at ASC, id DESC',
  )).map(Todo.fromMap).toList();
  Future<int> saveTodo(Todo t) async {
    if (t.id == null) {
      return db.insert('todos', t.toMap()..remove('id'));
    }
    await db.update('todos', t.toMap(), where: 'id = ?', whereArgs: [t.id]);
    return t.id!;
  }

  Future<void> deleteTodo(int id) async {
    await db.delete('todos', where: 'id = ?', whereArgs: [id]);
  }

  Future<List<AiReport>> reports(String kind) async =>
      (await db.query('reports', where: 'kind = ?', whereArgs: [kind]))
          .map(
            (m) => AiReport.fromJson(
              jsonDecode(m['payload'] as String) as Map<String, dynamic>,
            ),
          )
          .toList();
  Future<void> saveReport(AiReport r) async {
    await db.insert('reports', {
      'id': r.id,
      'kind': r.kind,
      'payload': jsonEncode(r.toJson()),
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  // --- Local account store (phone + salted PBKDF2 password) ---
  Future<bool> accountExists(String phone) async {
    final rows = await db.query(
      'accounts',
      where: 'phone = ?',
      whereArgs: [phone],
      limit: 1,
    );
    return rows.isNotEmpty;
  }

  Future<void> createAccount(String phone, String salt, String hash) async {
    await db.insert('accounts', {
      'phone': phone,
      'salt': salt,
      'hash': hash,
      'created_at': DateTime.now().millisecondsSinceEpoch,
    });
  }

  Future<Map<String, String>?> accountCredentials(String phone) async {
    final rows = await db.query(
      'accounts',
      where: 'phone = ?',
      whereArgs: [phone],
      limit: 1,
    );
    if (rows.isEmpty) return null;
    return {
      'salt': rows.first['salt'] as String,
      'hash': rows.first['hash'] as String,
    };
  }

  Future<void> updateAccountPassword(
    String phone,
    String salt,
    String hash,
  ) async {
    await db.update(
      'accounts',
      {'salt': salt, 'hash': hash},
      where: 'phone = ?',
      whereArgs: [phone],
    );
  }
}
