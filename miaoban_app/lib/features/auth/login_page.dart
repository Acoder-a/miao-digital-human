import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import 'auth_shared.dart';

class LoginPage extends StatefulWidget {
  const LoginPage({super.key});

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  static const expressions = [
    'smile.gif',
    'laugh.gif',
    'shy.gif',
    'snigger.gif',
    'yummy.gif',
    'ponder.gif',
    'shocked.gif',
    'question.gif',
    'music.gif',
  ];

  final phone = TextEditingController();
  final password = TextEditingController();
  bool showPassword = false;
  bool loading = false;

  @override
  void dispose() {
    phone.dispose();
    password.dispose();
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
    final phoneValue = phone.text.trim();
    final passwordValue = password.text;
    if (!isValidPhone(phoneValue)) {
      _snack('请输入正确的 11 位手机号');
      return;
    }
    if (passwordValue.length < 6) {
      _snack('请输入至少 6 位的密码');
      return;
    }
    setState(() => loading = true);
    final app = AppScope.of(context);
    try {
      await app.loginLocal(phoneValue, passwordValue);
      if (mounted) context.go('/');
    } on StateError catch (e) {
      if (mounted) _snack(e.message);
    } catch (e) {
      if (mounted) _snack('登录失败：$e');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Theme(
      data: Theme.of(context).copyWith(brightness: Brightness.light),
      child: Scaffold(
        backgroundColor: const Color(0xfffffbf6),
        body: Stack(
          children: [
            const Positioned(
              top: -90,
              right: -70,
              child: SoftCircle(size: 250, color: Color(0xffffd8c7)),
            ),
            const Positioned(
              top: 310,
              left: -100,
              child: SoftCircle(size: 260, color: Color(0xffd8edf1)),
            ),
            const Positioned(
              bottom: -120,
              right: -80,
              child: SoftCircle(size: 280, color: Color(0xffffe3b8)),
            ),
            SafeArea(
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 470),
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.fromLTRB(22, 18, 22, 28),
                    child: AutofillGroup(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Row(
                            children: [
                              Container(
                                width: 44,
                                height: 44,
                                decoration: const BoxDecoration(
                                  color: Color(0xff263238),
                                  shape: BoxShape.circle,
                                ),
                                child: const Icon(
                                  Icons.pets_rounded,
                                  color: Colors.white,
                                  size: 23,
                                ),
                              ),
                              const SizedBox(width: 12),
                              const Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    '喵伴 · 随行',
                                    style: TextStyle(
                                      color: Color(0xff202124),
                                      fontWeight: FontWeight.w800,
                                      fontSize: 22,
                                      letterSpacing: .6,
                                    ),
                                  ),
                                  Text(
                                    '每一刻，都有人温柔记得',
                                    style: TextStyle(
                                      color: Color(0xff7c7c85),
                                      fontSize: 12,
                                    ),
                                  ),
                                ],
                              ),
                            ],
                          ),
                          const SizedBox(height: 20),
                          _ExpressionGrid(expressions: expressions),
                          const SizedBox(height: 22),
                          Container(
                            padding: const EdgeInsets.fromLTRB(20, 22, 20, 20),
                            decoration: BoxDecoration(
                              color: Colors.white.withValues(alpha: .94),
                              borderRadius: BorderRadius.circular(28),
                              border: Border.all(
                                color: const Color(0xffece8e2),
                              ),
                              boxShadow: const [
                                BoxShadow(
                                  color: Color(0x140f2430),
                                  blurRadius: 28,
                                  offset: Offset(0, 12),
                                ),
                              ],
                            ),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.stretch,
                              children: [
                                const Text(
                                  '欢迎回来',
                                  style: TextStyle(
                                    color: Color(0xff202124),
                                    fontWeight: FontWeight.w800,
                                    fontSize: 25,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                const Text(
                                  '登录后，继续收藏属于你的生活片段',
                                  style: TextStyle(
                                    color: Color(0xff777780),
                                    fontSize: 13,
                                  ),
                                ),
                                const SizedBox(height: 18),
                                TextField(
                                  controller: phone,
                                  // 数字键盘更适合手机号；在桌面模拟器中也能稳定接收键盘数字输入。
                                  keyboardType: TextInputType.number,
                                  autofillHints: const [
                                    AutofillHints.username,
                                  ],
                                  inputFormatters: [
                                    FilteringTextInputFormatter.digitsOnly,
                                    LengthLimitingTextInputFormatter(11),
                                  ],
                                  textInputAction: TextInputAction.next,
                                  decoration: authFieldDecoration(
                                    '请输入手机号',
                                    Icons.phone_iphone_rounded,
                                  ),
                                ),
                                const SizedBox(height: 12),
                                TextField(
                                  controller: password,
                                  obscureText: !showPassword,
                                  autofillHints: const [AutofillHints.password],
                                  textInputAction: TextInputAction.done,
                                  onSubmitted: (_) => _submit(),
                                  decoration: authFieldDecoration(
                                    '请输入密码',
                                    Icons.lock_outline_rounded,
                                    suffix: IconButton(
                                      tooltip: showPassword ? '隐藏密码' : '显示密码',
                                      onPressed: () => setState(
                                        () => showPassword = !showPassword,
                                      ),
                                      icon: Icon(
                                        showPassword
                                            ? Icons.visibility_off_outlined
                                            : Icons.visibility_outlined,
                                        color: const Color(0xff8b8d96),
                                      ),
                                    ),
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Row(
                                  children: [
                                    TextButton(
                                      onPressed: loading
                                          ? null
                                          : () => context.go('/register'),
                                      child: const Text('注册账号'),
                                    ),
                                    const Spacer(),
                                    TextButton(
                                      onPressed: loading
                                          ? null
                                          : () => context.go('/forgot'),
                                      child: const Text('忘记密码？'),
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 2),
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
                                        : const Row(
                                            mainAxisAlignment:
                                                MainAxisAlignment.center,
                                            children: [
                                              Text(
                                                '登录喵伴',
                                                style: TextStyle(
                                                  fontWeight: FontWeight.w800,
                                                  fontSize: 16,
                                                ),
                                              ),
                                              SizedBox(width: 8),
                                              Icon(
                                                Icons.arrow_forward_rounded,
                                                size: 19,
                                              ),
                                            ],
                                          ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(height: 16),
                          const Row(
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              Icon(
                                Icons.lock_outline_rounded,
                                size: 14,
                                color: Color(0xff92929b),
                              ),
                              SizedBox(width: 5),
                              Flexible(
                                child: Text(
                                  '账号由喵伴服务安全验证，登录后自动连接 AI',
                                  textAlign: TextAlign.center,
                                  style: TextStyle(
                                    color: Color(0xff92929b),
                                    fontSize: 12,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ExpressionGrid extends StatelessWidget {
  final List<String> expressions;
  const _ExpressionGrid({required this.expressions});

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(10),
    decoration: BoxDecoration(
      color: Colors.white.withValues(alpha: .76),
      borderRadius: BorderRadius.circular(28),
      border: Border.all(color: Colors.white),
      boxShadow: const [
        BoxShadow(
          color: Color(0x121d3947),
          blurRadius: 24,
          offset: Offset(0, 10),
        ),
      ],
    ),
    child: GridView.builder(
      shrinkWrap: true,
      physics: const NeverScrollableScrollPhysics(),
      gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
        crossAxisCount: 3,
        mainAxisSpacing: 8,
        crossAxisSpacing: 8,
      ),
      itemCount: expressions.length,
      itemBuilder: (context, index) => Padding(
        padding: const EdgeInsets.all(4),
        child: PhysicalModel(
          shape: BoxShape.circle,
          color: Colors.black,
          elevation: 2,
          shadowColor: const Color(0x30000000),
          clipBehavior: Clip.antiAliasWithSaveLayer,
          child: ClipOval(
            clipBehavior: Clip.antiAliasWithSaveLayer,
            child: Stack(
              fit: StackFit.expand,
              children: [
                Image.asset(
                  'assets/emote_thumbs/${expressions[index].replaceFirst('.gif', '.png')}',
                  fit: BoxFit.cover,
                ),
                Image.asset(
                  'assets/emotes/${expressions[index]}',
                  key: ValueKey('login-expression-$index'),
                  fit: BoxFit.cover,
                  gaplessPlayback: true,
                  semanticLabel: '喵伴圆形动态表情 ${index + 1}',
                  frameBuilder: (context, child, frame, loadedSynchronously) =>
                      loadedSynchronously || frame != null
                      ? child
                      : const SizedBox.shrink(),
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}
