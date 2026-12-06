import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'package:miaoban_app/services/local/database_service.dart';

void main() {
  setUpAll(() {
    databaseFactory = databaseFactoryFfi;
    sqfliteFfiInit();
  });

  test('accounts table: create / exists / credentials / reset', () async {
    final dir = await Directory.systemTemp.createTemp('miaoban-auth-');
    final db = DatabaseService();
    await db.open(path: '${dir.path}/test.db');

    const phone = '13800138000';
    expect(await db.accountExists(phone), isFalse);

    await db.createAccount(phone, 'salt123', 'hashabc');
    expect(await db.accountExists(phone), isTrue);

    final creds = await db.accountCredentials(phone);
    expect(creds, isNotNull);
    expect(creds!['salt'], 'salt123');
    expect(creds['hash'], 'hashabc');

    await db.updateAccountPassword(phone, 'newsalt', 'newhash');
    final creds2 = await db.accountCredentials(phone);
    expect(creds2!['salt'], 'newsalt');
    expect(creds2['hash'], 'newhash');

    // 不应存在另一个手机号对应的账户。
    expect(await db.accountExists('13900139000'), isFalse);

    await db.db.close();
    await dir.delete(recursive: true);
  });
}
