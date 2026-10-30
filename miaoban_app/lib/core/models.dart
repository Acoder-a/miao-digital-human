enum MediaKind { photo, video, audio, collage }

class MediaEntry {
  final int? id;
  final String title, path;
  final MediaKind kind;
  final DateTime createdAt;
  final int bytes, durationMs;
  final int? width, height;
  final double? fps;
  final bool favorite;
  final String? category;
  const MediaEntry({
    this.id,
    required this.title,
    required this.path,
    required this.kind,
    required this.createdAt,
    required this.bytes,
    this.durationMs = 0,
    this.width,
    this.height,
    this.fps,
    this.favorite = false,
    this.category,
  });
  Map<String, Object?> toMap() => {
    'id': id,
    'title': title,
    'path': path,
    'kind': kind.name,
    'created_at': createdAt.millisecondsSinceEpoch,
    'bytes': bytes,
    'duration_ms': durationMs,
    'width': width,
    'height': height,
    'fps': fps,
    'favorite': favorite ? 1 : 0,
    'category': category,
  };
  factory MediaEntry.fromMap(Map<String, Object?> m) => MediaEntry(
    id: m['id'] as int,
    title: m['title'] as String,
    path: m['path'] as String,
    kind: MediaKind.values.byName(m['kind'] as String),
    createdAt: DateTime.fromMillisecondsSinceEpoch(m['created_at'] as int),
    bytes: m['bytes'] as int,
    durationMs: m['duration_ms'] as int,
    width: m['width'] as int?,
    height: m['height'] as int?,
    fps: (m['fps'] as num?)?.toDouble(),
    favorite: m['favorite'] == 1,
    category: m['category'] as String?,
  );
}

class Todo {
  final int? id;
  final String title, note;
  final DateTime createdAt;
  final DateTime? dueAt;
  final bool done, reminder;
  const Todo({
    this.id,
    required this.title,
    this.note = '',
    required this.createdAt,
    this.dueAt,
    this.done = false,
    this.reminder = false,
  });
  Map<String, Object?> toMap() => {
    'id': id,
    'title': title,
    'note': note,
    'created_at': createdAt.millisecondsSinceEpoch,
    'due_at': dueAt?.millisecondsSinceEpoch,
    'done': done ? 1 : 0,
    'reminder': reminder ? 1 : 0,
  };
  factory Todo.fromMap(Map<String, Object?> m) => Todo(
    id: m['id'] as int,
    title: m['title'] as String,
    note: m['note'] as String,
    createdAt: DateTime.fromMillisecondsSinceEpoch(m['created_at'] as int),
    dueAt: m['due_at'] == null
        ? null
        : DateTime.fromMillisecondsSinceEpoch(m['due_at'] as int),
    done: m['done'] == 1,
    reminder: m['reminder'] == 1,
  );
  Todo copyWith({int? id, bool? done, bool? reminder}) => Todo(
    id: id ?? this.id,
    title: title,
    note: note,
    createdAt: createdAt,
    dueAt: dueAt,
    done: done ?? this.done,
    reminder: reminder ?? this.reminder,
  );
}

enum AiTaskState { unavailable, queued, running, succeeded, failed, cancelled }

class AiReport {
  final String id, kind, title, audioPath;
  final DateTime createdAt;
  final Map<String, dynamic> content;
  final AiTaskState state;
  const AiReport({
    required this.id,
    required this.kind,
    required this.title,
    required this.audioPath,
    required this.createdAt,
    required this.content,
    required this.state,
  });
  factory AiReport.fromJson(Map<String, dynamic> j) => AiReport(
    id: j['id'] as String,
    kind: j['kind'] as String,
    title: j['title'] as String,
    audioPath: j['audio_path'] as String,
    createdAt: DateTime.parse(j['created_at'] as String),
    content: Map<String, dynamic>.from(j['content'] as Map),
    state: AiTaskState.values.byName(j['state'] as String),
  );
  Map<String, dynamic> toJson() => {
    'id': id,
    'kind': kind,
    'title': title,
    'audio_path': audioPath,
    'created_at': createdAt.toIso8601String(),
    'content': content,
    'state': state.name,
  };
}

class Expression {
  final String id, label, source, thumbnail;
  final bool custom;
  const Expression({
    required this.id,
    required this.label,
    required this.source,
    required this.thumbnail,
    this.custom = false,
  });
  factory Expression.fromJson(Map<String, dynamic> j) => Expression(
    id: j['id'] as String,
    label: j['label'] as String,
    source: j['asset'] as String,
    thumbnail: j['thumbnail'] as String,
    custom: j['custom'] == true,
  );
  Map<String, dynamic> toJson() => {
    'id': id,
    'label': label,
    'asset': source,
    'thumbnail': thumbnail,
    'custom': custom,
  };
}

String dateLabel(DateTime d) =>
    '${d.year}.${d.month.toString().padLeft(2, '0')}.${d.day.toString().padLeft(2, '0')}';
String timeLabel(DateTime d) =>
    '${dateLabel(d)} ${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';
String durationLabel(int ms) {
  final s = ms ~/ 1000;
  return '${(s ~/ 60).toString().padLeft(2, '0')}:${(s % 60).toString().padLeft(2, '0')}';
}

String sizeLabel(int bytes) => bytes < 1024 * 1024
    ? '${(bytes / 1024).toStringAsFixed(1)} KB'
    : '${(bytes / 1048576).toStringAsFixed(1)} MB';
