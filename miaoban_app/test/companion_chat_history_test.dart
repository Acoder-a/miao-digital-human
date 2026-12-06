import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:miaoban_app/services/local/companion_chat_history.dart';
import 'package:path/path.dart' as p;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

void main() {
  late Directory folder;
  late String path;
  late Database db;

  setUpAll(sqfliteFfiInit);

  setUp(() async {
    folder = await Directory.systemTemp.createTemp('miaoban-chat-history-');
    path = p.join(folder.path, 'chat.db');
    db = await databaseFactoryFfi.openDatabase(path);
  });

  tearDown(() async {
    await db.close();
    await folder.delete(recursive: true);
  });

  test(
    'preserves the conversation, title and ordered messages on reopen',
    () async {
      final history = CompanionChatHistory(db, accountId: 'account-a');
      final chat = await history.create();
      expect(chat.title, '新对话');

      final withTitle = await history.appendMessage(
        chat.id,
        const ChatMessage(role: ChatRole.user, text: '上次组会说了什么？'),
      );
      expect(withTitle!.title, '上次组会说了什么？');
      await history.appendMessage(
        chat.id,
        const ChatMessage(
          role: ChatRole.assistant,
          text: '已提交记忆检索',
          jobId: 'job-42',
        ),
      );
      await history.appendMessage(
        chat.id,
        const ChatMessage(role: ChatRole.user, text: '请查询这周的'),
      );

      await db.close();
      db = await databaseFactoryFfi.openDatabase(path);
      final reopened = CompanionChatHistory(db, accountId: 'account-a');
      final list = await reopened.list();
      expect(list.single.id, chat.id);
      expect(list.single.title, '上次组会说了什么？');
      expect(list.single.updatedAt.isBefore(chat.createdAt), isFalse);

      final messages = await reopened.messages(chat.id);
      expect(messages.map((message) => message.role), [
        ChatRole.user,
        ChatRole.assistant,
        ChatRole.user,
      ]);
      expect(messages.map((message) => message.text), [
        '上次组会说了什么？',
        '已提交记忆检索',
        '请查询这周的',
      ]);
      expect(messages[1].jobId, 'job-42');
    },
  );

  test('isolates list, read, append and delete by account', () async {
    final owner = CompanionChatHistory(db, accountId: 'account-a');
    final other = CompanionChatHistory(db, accountId: 'account-b');
    final chats = await Future.wait([owner.create(), other.create()]);
    final chat = chats.first;
    const message = ChatMessage(role: ChatRole.user, text: '仅当前账号可见');

    expect(chats.first.id, isNot(chats.last.id));
    await owner.appendMessage(chat.id, message);
    expect((await other.list()).single.id, chats.last.id);
    expect(await other.messages(chat.id), isEmpty);
    expect(await other.appendMessage(chat.id, message), isNull);
    await other.delete(chat.id);
    expect((await owner.messages(chat.id)).single.text, message.text);
  });

  test('deletion clears messages and discards a late reply', () async {
    final history = CompanionChatHistory(db, accountId: 'account-a');
    final chat = await history.create();
    await history.appendMessage(
      chat.id,
      const ChatMessage(role: ChatRole.user, text: '你好'),
    );
    await history.delete(chat.id);
    expect(
      await history.appendMessage(
        chat.id,
        const ChatMessage(role: ChatRole.assistant, text: '迟来的回复'),
      ),
      isNull,
    );
    expect(await history.messages(chat.id), isEmpty);
    expect(await history.list(), isEmpty);
    expect(() => CompanionChatHistory(db, accountId: ' '), throwsArgumentError);
  });
}
