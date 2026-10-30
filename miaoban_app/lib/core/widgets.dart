import 'dart:io';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../app/app_controller.dart';
import 'models.dart';

void toast(BuildContext context, String text) {
  if (context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }
}

Future<void> guarded(
  BuildContext context,
  Future<void> Function() action,
) async {
  try {
    await action();
  } catch (e) {
    if (context.mounted) {
      AppScope.of(context).expressions.setState('error', temporary: true);
      toast(context, '操作未完成：$e');
    }
  }
}

Future<bool> confirmDelete(BuildContext context, String title) async =>
    await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('确认删除？'),
        content: Text('“$title”将从喵伴本地资料中删除。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('保留'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text('删除'),
          ),
        ],
      ),
    ) ??
    false;

class ExpressionView extends StatelessWidget {
  final Expression expression;
  final double size;
  final bool animate;
  const ExpressionView({
    super.key,
    required this.expression,
    this.size = 200,
    this.animate = true,
  });
  @override
  Widget build(BuildContext context) {
    final path = animate ? expression.source : expression.thumbnail;
    final fallback = Container(
      color: Colors.black,
      alignment: Alignment.center,
      child: const Icon(Icons.pets, color: Colors.white),
    );
    return Semantics(
      label: '喵伴表情：${expression.label}',
      child: Container(
        width: size,
        height: size,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: Colors.black,
          border: Border.all(
            color: Theme.of(context).colorScheme.outlineVariant,
            width: 4,
          ),
        ),
        child: ClipOval(
          child: expression.custom
              ? Image.file(
                  File(path),
                  fit: BoxFit.cover,
                  errorBuilder: (_, e, s) => fallback,
                )
              : Image.asset(
                  path,
                  key: ValueKey(path),
                  fit: BoxFit.cover,
                  gaplessPlayback: true,
                  errorBuilder: (_, e, s) => fallback,
                ),
        ),
      ),
    );
  }
}

class SectionTitle extends StatelessWidget {
  final String title;
  final String? action;
  final VoidCallback? onTap;
  const SectionTitle(this.title, {super.key, this.action, this.onTap});
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 24, bottom: 12),
    child: Row(
      children: [
        Expanded(
          child: Text(
            title,
            style: Theme.of(context).textTheme.titleLarge
                ?.copyWith(fontWeight: FontWeight.w700),
          ),
        ),
        if (action != null) TextButton(onPressed: onTap, child: Text(action!)),
      ],
    ),
  );
}

class EmptyState extends StatelessWidget {
  final String title, subtitle;
  final IconData icon;
  final Widget? action;
  const EmptyState({
    super.key,
    required this.title,
    required this.subtitle,
    this.icon = Icons.auto_awesome_outlined,
    this.action,
  });
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 16),
    child: Column(
      children: [
        Icon(icon, size: 36, color: Theme.of(context).colorScheme.primary),
        const SizedBox(height: 14),
        Text(
          title,
          style: Theme.of(context).textTheme.titleMedium,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 8),
        Text(
          subtitle,
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.bodyMedium
              ?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant),
        ),
        if (action != null)
          Padding(padding: const EdgeInsets.only(top: 16), child: action!),
      ],
    ),
  );
}

class InfoCard extends StatelessWidget {
  final String text;
  final IconData icon;
  const InfoCard(this.text, {super.key, this.icon = Icons.info_outline});
  @override
  Widget build(BuildContext context) => Card(
    color: Theme.of(context).colorScheme.secondaryContainer,
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 20),
          const SizedBox(width: 10),
          Expanded(child: Text(text)),
        ],
      ),
    ),
  );
}

class MediaTile extends StatelessWidget {
  final MediaEntry entry;
  const MediaTile(this.entry, {super.key});
  @override
  Widget build(BuildContext context) => Card(
    child: ListTile(
      leading: SizedBox(
        width: 52,
        height: 52,
        child: ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child:
              entry.kind == MediaKind.photo || entry.kind == MediaKind.collage
              ? Image.file(
                  File(entry.path),
                  fit: BoxFit.cover,
                  cacheWidth: 150,
                  errorBuilder: (_, e, s) =>
                      const Icon(Icons.broken_image_outlined),
                )
              : ColoredBox(
                  color: Theme.of(context).colorScheme.primaryContainer,
                  child: Icon(
                    entry.kind == MediaKind.audio
                        ? Icons.graphic_eq
                        : Icons.play_arrow_rounded,
                  ),
                ),
        ),
      ),
      title: Text(entry.title, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text(
        '${timeLabel(entry.createdAt)} · ${sizeLabel(entry.bytes)}',
        maxLines: 2,
      ),
      trailing: entry.favorite
          ? const Icon(Icons.favorite, size: 18, color: Colors.pinkAccent)
          : const Icon(Icons.chevron_right),
      onTap: () => context.push('/media/${entry.id}'),
    ),
  );
}

class PageBody extends StatelessWidget {
  final List<Widget> children;
  const PageBody({super.key, required this.children});
  @override
  Widget build(BuildContext context) => Center(
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 720),
      child: ListView(
        padding: const EdgeInsets.fromLTRB(20, 12, 20, 32),
        children: children,
      ),
    ),
  );
}
