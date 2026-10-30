import 'dart:async';
import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import 'auth_shared.dart';

class ForgotPasswordPage extends StatefulWidget {
  const ForgotPasswordPage({super.key});

  @override
  State<ForgotPasswordPage> createState() => _ForgotPasswordPageState();
}

class _ForgotPasswordPageState extends State<ForgotPasswordPage> {
  final phone = TextEditingController();
  final code = TextEditingController();
  final password = TextEditingController();
  final confirm = TextEditingController();
  bool showPassword = false;
  bool showConfirm = false;
  bool loading = false;
  bool codeSent = false;
  String? mockCode;
  int cooldown = 0;
  Timer? timer;
  final formKey = GlobalKey<FormState>();

  @override
  void dispose() {
    timer?.cancel();
    phone.dispose();
    code.dispose();
    password.dispose();
    confirm.dispose();
    super.dispose();
  }

  void _snack(String message, {bool long = false}) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(message),
          behavior: SnackBarBehavior.floating,
          duration: Duration(seconds: long ? 8 : 4),
        ),
      );
  }

  Future<void> _sendCode() async {
    final phoneValue = phone.text.trim();
    if (!isValidPhone(phoneValue)) {
      _snack('请先填写正确的 11 位手机号');
      return;
    }
    final app = AppScope.of(context);
    // 账号存在后端，必须用后端校验，不能用本机 SQLite（新设备本机库是空的，
    // 会误报“该手机号尚未注册”）。
    final exists = await app.backendAccountExists(phoneValue);
    if (!exists) {
      _snack('该手机号尚未注册，或当前无法连接账号服务，请检查网络');
      return;
    }
    final generated = (100000 + Random.secure().nextInt(900000)).toString();
    setState(() {
      mockCode = generated;
      codeSent = true;
      cooldown = 60;
    });
    timer?.cancel();
    timer = Timer.periodic(const Duration(seconds: 1), (t) {
      if (!mounted) {
        t.cancel();
        return;
      }
      if (cooldown <= 1) {
        setState(() => cooldown = 0);
        t.cancel();
      } else {
        setState(() => cooldown -= 1);
      }
    });
    _snack('（演示验证码，无需真实短信）本次验证码为 $generated', long: true);
  }

  Future<void> _submit() async {
    if (!formKey.currentState!.validate()) return;
    if (mockCode == null || code.text.trim() != mockCode) {
      _snack('验证码不正确');
      return;
    }
    if (password.text != confirm.text) {
      _snack('两次输入的密码不一致');
      return;
    }
    setState(() => loading = true);
    final app = AppScope.of(context);
    final phoneValue = phone.text.trim();
    try {
      await app.resetPasswordRemote(phoneValue, password.text);
      if (mounted) {
        _snack('密码已重置，请用新密码登录');
        context.go('/login');
      }
    } on StateError catch (e) {
      if (mounted) _snack(e.message);
    } catch (e) {
      if (mounted) _snack('重置失败：$e');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) => AuthScaffold(
    child: Form(
      key: formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Align(
            alignment: Alignment.centerLeft,
            child: IconButton(
              tooltip: '返回登录',
              onPressed: loading
                  ? null
                  : () =>
                        context.canPop() ? context.pop() : context.go('/login'),
              icon: const Icon(Icons.arrow_back_rounded),
            ),
          ),
          const SizedBox(height: 4),
          const Text(
            '找回密码',
            style: TextStyle(
              color: Color(0xff202124),
              fontWeight: FontWeight.w800,
              fontSize: 26,
            ),
          ),
          const SizedBox(height: 4),
          const Text(
            '验证手机号后，即可设置新密码',
            style: TextStyle(color: Color(0xff777780), fontSize: 13),
          ),
          const SizedBox(height: 22),
          TextFormField(
            controller: phone,
            keyboardType: TextInputType.phone,
            autofillHints: const [AutofillHints.telephoneNumber],
            inputFormatters: [
              FilteringTextInputFormatter.digitsOnly,
              LengthLimitingTextInputFormatter(11),
            ],
            textInputAction: TextInputAction.next,
            enabled: !loading,
            decoration: authFieldDecoration(
              '请输入手机号',
              Icons.phone_iphone_rounded,
            ),
            validator: phoneError,
          ),
          const SizedBox(height: 12),
          TextFormField(
            controller: code,
            keyboardType: TextInputType.number,
            inputFormatters: [
              FilteringTextInputFormatter.digitsOnly,
              LengthLimitingTextInputFormatter(6),
            ],
            textInputAction: TextInputAction.next,
            enabled: !loading,
            decoration: authFieldDecoration(
              '请输入验证码',
              Icons.sms_outlined,
              suffix: TextButton(
                onPressed: (loading || cooldown > 0) ? null : _sendCode,
                child: Text(cooldown > 0 ? '${cooldown}s 后重发' : '获取验证码'),
              ),
            ),
            validator: (v) {
              if ((v ?? '').trim().isEmpty) return '请输入验证码';
              return null;
            },
          ),
          const SizedBox(height: 12),
          TextFormField(
            controller: password,
            obscureText: !showPassword,
            autofillHints: const [AutofillHints.newPassword],
            textInputAction: TextInputAction.next,
            enabled: !loading,
            decoration: authFieldDecoration(
              '设置新密码（至少 6 位）',
              Icons.lock_outline_rounded,
              suffix: IconButton(
                tooltip: showPassword ? '隐藏密码' : '显示密码',
                onPressed: () => setState(() => showPassword = !showPassword),
                icon: Icon(
                  showPassword
                      ? Icons.visibility_off_outlined
                      : Icons.visibility_outlined,
                  color: const Color(0xff8b8d96),
                ),
              ),
            ),
            validator: (v) => passwordError(v, label: '新密码'),
          ),
          const SizedBox(height: 12),
          TextFormField(
            controller: confirm,
            obscureText: !showConfirm,
            autofillHints: const [AutofillHints.newPassword],
            textInputAction: TextInputAction.done,
            enabled: !loading,
            onFieldSubmitted: (_) => _submit(),
            decoration: authFieldDecoration(
              '再次输入新密码',
              Icons.lock_outline_rounded,
              suffix: IconButton(
                tooltip: showConfirm ? '隐藏密码' : '显示密码',
                onPressed: () => setState(() => showConfirm = !showConfirm),
                icon: Icon(
                  showConfirm
                      ? Icons.visibility_off_outlined
                      : Icons.visibility_outlined,
                  color: const Color(0xff8b8d96),
                ),
              ),
            ),
            validator: (v) => confirmError(v, password.text, label: '新密码'),
          ),
          const SizedBox(height: 20),
          SizedBox(
            height: 54,
            child: FilledButton(
              onPressed: loading ? null : _submit,
              style: FilledButton.styleFrom(
                backgroundColor: const Color(0xff263238),
                foregroundColor: Colors.white,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(18),
                ),
              ),
              child: loading
                  ? const SizedBox(
                      width: 22,
                      height: 22,
                      child: CircularProgressIndicator(
                        strokeWidth: 2.4,
                        color: Colors.white,
                      ),
                    )
                  : const Text(
                      '重置密码',
                      style: TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: 16,
                      ),
                    ),
            ),
          ),
          const SizedBox(height: 14),
          Center(
            child: TextButton(
              onPressed: loading ? null : () => context.go('/login'),
              child: const Text('想起密码了？去登录'),
            ),
          ),
        ],
      ),
    ),
  );
}
