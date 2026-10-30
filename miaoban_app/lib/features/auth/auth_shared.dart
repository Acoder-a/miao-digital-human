import 'package:flutter/material.dart';

/// 浅色认证页面（登录、注册、找回密码）共用的样式与输入校验。
InputDecoration authFieldDecoration(
  String hint,
  IconData icon, {
  Widget? suffix,
}) => InputDecoration(
  hintText: hint,
  hintStyle: const TextStyle(color: Color(0xff9a9aa5)),
  prefixIcon: Icon(icon, color: const Color(0xff56788b)),
  suffixIcon: suffix,
  filled: true,
  fillColor: const Color(0xfff7f8fa),
  contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
  border: OutlineInputBorder(
    borderRadius: BorderRadius.circular(18),
    borderSide: const BorderSide(color: Color(0xffe5e7eb)),
  ),
  enabledBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(18),
    borderSide: const BorderSide(color: Color(0xffe5e7eb)),
  ),
  focusedBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(18),
    borderSide: const BorderSide(color: Color(0xff5f96a8), width: 1.6),
  ),
  errorBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(18),
    borderSide: const BorderSide(color: Color(0xffd9534f), width: 1.4),
  ),
  focusedErrorBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(18),
    borderSide: const BorderSide(color: Color(0xffd9534f), width: 1.6),
  ),
);

bool isValidPhone(String phone) => RegExp(r'^1\d{10}$').hasMatch(phone);

String? phoneError(String? value) {
  final phone = (value ?? '').trim();
  if (phone.isEmpty) return '请输入手机号';
  if (!isValidPhone(phone)) return '请输入正确的 11 位手机号';
  return null;
}

String? passwordError(String? value, {String label = '密码'}) {
  final password = value ?? '';
  if (password.isEmpty) return '请输入$label';
  if (password.length < 6) return '$label至少 6 位';
  return null;
}

String? confirmError(String? value, String password, {String label = '密码'}) {
  if (value != password) return '两次输入的$label不一致';
  return null;
}

/// 用作背景点缀的柔和渐变圆形。
class SoftCircle extends StatelessWidget {
  final double size;
  final Color color;
  const SoftCircle({super.key, required this.size, required this.color});

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      shape: BoxShape.circle,
      gradient: RadialGradient(
        colors: [color.withValues(alpha: .7), color.withValues(alpha: 0)],
      ),
    ),
  );
}

/// 认证页共用的浅色全屏布局，统一暖色背景和居中的限宽滚动区域。
class AuthScaffold extends StatelessWidget {
  final Widget child;
  const AuthScaffold({super.key, required this.child});

  @override
  Widget build(BuildContext context) => Theme(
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
                  child: child,
                ),
              ),
            ),
          ),
        ],
      ),
    ),
  );
}
