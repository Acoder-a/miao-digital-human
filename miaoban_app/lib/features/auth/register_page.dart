import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import 'auth_shared.dart';

class RegisterPage extends StatefulWidget {
  const RegisterPage({super.key});

  @override
  State<RegisterPage> createState() => _RegisterPageState();
}

class _RegisterPageState extends State<RegisterPage> {
  final phone = TextEditingController();
  final password = TextEditingController();
  final confirm = TextEditingController();
  bool showPassword = false;
  bool showConfirm = false;
  bool loading = false;
  final formKey = GlobalKey<FormState>();

  @override
  void dispose() {
    phone.dispose();
    password.dispose();
    confirm.dispose();
    super.dispose();
  }

  void _snack(String message) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(content: Text(message), behavior: SnackBarBehavior.floating),
      );
  }

  Future<void> _submit() async {
    if (!formKey.currentState!.validate()) return;
    if (password.text != confirm.text) {
      _snack('两次输入的密码不一致');
      return;
    }
    setState(() => loading = true);
    final app = AppScope.of(context);
    final phoneValue = phone.text.trim();
    try {
      await app.registerLocal(phoneValue, password.text);
      await app.loginLocal(phoneValue, password.text);
      if (mounted) {
        _snack('注册成功，已自动登录');
        context.go('/');
      }
    } on StateError catch (e) {
      if (mounted) _snack(e.message);
    } catch (e) {
      if (mounted) _snack('注册失败：$e');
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
            '创建账号',
            style: TextStyle(
              color: Color(0xff202124),
              fontWeight: FontWeight.w800,
              fontSize: 26,
            ),
          ),
          const SizedBox(height: 4),
          const Text(
            '用手机号注册喵伴账号，登录后自动连接 AI 服务',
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
            decoration: authFieldDecoration(
              '请输入手机号',
              Icons.phone_iphone_rounded,
            ),
            validator: phoneError,
          ),
          const SizedBox(height: 12),
          TextFormField(
            controller: password,
            obscureText: !showPassword,
            autofillHints: const [AutofillHints.newPassword],
            textInputAction: TextInputAction.next,
            decoration: authFieldDecoration(
              '设置密码（至少 6 位）',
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
            validator: passwordError,
          ),
          const SizedBox(height: 12),
          TextFormField(
            controller: confirm,
            obscureText: !showConfirm,
            autofillHints: const [AutofillHints.newPassword],
            textInputAction: TextInputAction.done,
            onFieldSubmitted: (_) => _submit(),
            decoration: authFieldDecoration(
              '再次输入密码',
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
            validator: (v) => confirmError(v, password.text),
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
                      '注册并登录',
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
              child: const Text('已有账号？去登录'),
            ),
          ),
        ],
      ),
    ),
  );
}
