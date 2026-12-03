import 'dart:convert';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:sqflite/sqflite.dart';

enum ChatRole { user, assistant }

class ChatMessage {
  final ChatRole role;
  final String text;
  final String? jobId;

  const ChatMessage({required this.role, required this.text, this.jobId});

  ChatMessage._fromRow(Map<String, Object?> row)
    : role = ChatRole.values.byName(row['role'] as String),
      text = row['text'] as String,
      jobId = row['job_id'] as String?;
}

class ChatConversation {
  final String id;
  final String title;
  final DateTime createdAt;
  final DateTime updatedAt;

  ChatConversation._fromRow(Map<String, Object?> row)
    : id = row['id'] as String,
      title = row['title'] as String? ?? '新对话',
      createdAt = DateTime.fromMicrosecondsSinceEpoch(
        row['created_at'] as int,
        isUtc: true,
      ),
      updatedAt = DateTime.fromMicrosecondsSinceEpoch(
        row['updated_at'] as int,
        isUtc: true,
      );
}

/// 本机对话历史。每个实例只访问调用方明确指定的登录账号。
class CompanionChatHistory {
  static const _conversations = 'companion_chat_conversations';
  static const _messages = 'companion_chat_messages';
  static final _random = Random.secure();

  final Database _db;
  final String _owner;
  Future<void>? _initializing;

  CompanionChatHistory(this._db, {required String accountId})
    : _owner = sha256.convert(utf8.encode(accountId.trim())).toString() {
    if (accountId.trim().isEmpty) {
      throw ArgumentError('需要登录账号才能访问对话历史');
    }
  }

  Future<void> _ready() => _initializing ??= _initialize().catchError((
    Object error,
    StackTrace stack,
  ) {
    _initializing = null;
    Error.throwWithStackTrace(error, stack);
  });

  Future<void> _initialize() async {
    await _db.transaction((txn) async {
      await txn.execute('''
        CREATE TABLE IF NOT EXISTS $_conversations (
          owner TEXT NOT NULL,
          id TEXT NOT NULL,
          title TEXT,
          created_at INTEGER NOT NULL,
          updated_at INTEGER NOT NULL,
          PRIMARY KEY (owner, id)
        )
      ''');
      await txn.execute('''
        CREATE TABLE IF NOT EXISTS $_messages (
          seq INTEGER PRIMARY KEY AUTOINCREMENT,
          owner TEXT NOT NULL,
          conversation_id TEXT NOT NULL,
          role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
          text TEXT NOT NULL,
          job_id TEXT
        )
      ''');
      await txn.execute('''
        CREATE INDEX IF NOT EXISTS companion_chat_messages_by_conversation
        ON $_messages (owner, conversation_id, seq)
      ''');
    });
  }

  Future<List<ChatConversation>> list() async {
    await _ready();
    final rows = await _db.query(
      _conversations,
      where: 'owner = ?',
      whereArgs: [_owner],
      orderBy: 'updated_at DESC, created_at DESC, id DESC',
    );
    return List.unmodifiable(rows.map(ChatConversation._fromRow));
  }

  Future<ChatConversation> create() async {
    await _ready();
    final suffix = List.generate(
      16,
      (_) => _random.nextInt(256).toRadixString(16).padLeft(2, '0'),
    ).join();
    final now = DateTime.now().microsecondsSinceEpoch;
    final row = <String, Object?>{
      'owner': _owner,
      'id': 'chat-$suffix',
      'created_at': now,
      'updated_at': now,
    };
    await _db.insert(_conversations, row);
    return ChatConversation._fromRow(row);
  }

  Future<List<ChatMessage>> messages(String id) async {
    await _ready();
    final rows = await _db.query(
      _messages,
      where: 'owner = ? AND conversation_id = ?',
      whereArgs: [_owner, id],
      orderBy: 'seq ASC',
    );
    return List.unmodifiable(rows.map(ChatMessage._fromRow));
  }

  /// 已删除的对话不会因后台回复晚到而重新出现。
  Future<ChatConversation?> appendMessage(
    String id,
    ChatMessage message,
  ) async {
    if (message.text.trim().isEmpty) {
      throw ArgumentError('对话消息不能为空');
    }
    await _ready();
    return _db.transaction((txn) async {
      final rows = await txn.query(
        _conversations,
        where: 'owner = ? AND id = ?',
        whereArgs: [_owner, id],
        limit: 1,
      );
      if (rows.isEmpty) return null;
      final previous = rows.single;
      final title =
          previous['title'] as String? ??
          (message.role == ChatRole.user ? _titleFor(message.text) : null);
      final updates = {
        'title': title,
        'updated_at': max(
          DateTime.now().microsecondsSinceEpoch,
          previous['updated_at'] as int,
        ),
      };
      await txn.insert(_messages, {
        'owner': _owner,
        'conversation_id': id,
        'role': message.role.name,
        'text': message.text,
        'job_id': message.jobId,
      });
      await txn.update(
        _conversations,
        updates,
        where: 'owner = ? AND id = ?',
        whereArgs: [_owner, id],
      );
      return ChatConversation._fromRow({...previous, ...updates});
    });
  }

  Future<void> delete(String id) async {
    await _ready();
    await _db.transaction((txn) async {
      await txn.delete(
        _messages,
        where: 'owner = ? AND conversation_id = ?',
        whereArgs: [_owner, id],
      );
      await txn.delete(
        _conversations,
        where: 'owner = ? AND id = ?',
        whereArgs: [_owner, id],
      );
    });
  }

  String _titleFor(String text) {
    final characters = text.trim().replaceAll(RegExp(r'\s+'), ' ').runes;
    const titleLength = 30;
    final title = String.fromCharCodes(characters.take(titleLength));
    return characters.length <= titleLength ? title : '$title…';
  }
}
