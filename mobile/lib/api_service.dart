import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

class AppUser {
  final int id;
  final String username;
  final String fullName;
  final String role;
  AppUser(this.id, this.username, this.fullName, this.role);

  factory AppUser.fromJson(Map<String, dynamic> j) => AppUser(
        j['id'] as int,
        j['username'] as String,
        j['full_name'] as String,
        j['role'] as String,
      );
  bool get isAdmin => role == 'admin';
}

class Detection {
  final String label;
  final String display;
  final String category; // condicion | calidad | sano
  final double confidence;
  Detection(this.label, this.display, this.category, this.confidence);

  factory Detection.fromJson(Map<String, dynamic> j) => Detection(
        j['label'] as String,
        (j['display'] ?? j['label']) as String,
        (j['category'] ?? 'calidad') as String,
        (j['confidence'] as num).toDouble(),
      );
}

class DefectGroup {
  final String display;
  final String category;
  int count;
  DefectGroup(this.display, this.category, this.count);
}

class DetectionRecord {
  final int id;
  final DateTime createdAt;
  final String module;
  final String station;
  final String? varietyName;
  final int defectCount;
  final int conditionCount;
  final int qualityCount;
  final String annotatedUrl;
  final List<Detection> detections;

  DetectionRecord({
    required this.id,
    required this.createdAt,
    required this.module,
    required this.station,
    this.varietyName,
    required this.defectCount,
    required this.conditionCount,
    required this.qualityCount,
    required this.annotatedUrl,
    required this.detections,
  });

  factory DetectionRecord.fromJson(Map<String, dynamic> j, String base) =>
      DetectionRecord(
        id: j['id'] as int,
        createdAt: DateTime.parse(j['created_at'] as String).toLocal(),
        module: (j['module'] ?? '') as String,
        station: (j['station'] ?? '') as String,
        varietyName: j['variety_name'] as String?,
        defectCount: j['defect_count'] as int,
        conditionCount: j['condition_count'] as int,
        qualityCount: j['quality_count'] as int,
        annotatedUrl: '$base${j['annotated_url']}', // el servidor ya la entrega firmada
        detections: (j['detections'] as List)
            .map((e) => Detection.fromJson(e as Map<String, dynamic>))
            .toList(),
      );

  List<DefectGroup> get groups {
    final m = <String, DefectGroup>{};
    for (final d in detections) {
      final g = m.putIfAbsent(d.label, () => DefectGroup(d.display, d.category, 0));
      g.count++;
    }
    return m.values.toList();
  }
}

class CaptureVariety {
  final int id;
  final String name;

  const CaptureVariety(this.id, this.name);

  factory CaptureVariety.fromJson(Map<String, dynamic> json) =>
      CaptureVariety(json['id'] as int, json['name'] as String);
}

class CaptureStation {
  final String module;
  final String station;
  final String? farm;
  final List<CaptureVariety> varieties;

  const CaptureStation(this.module, this.station, {
    this.farm,
    this.varieties = const [],
  });

  factory CaptureStation.fromJson(Map<String, dynamic> json) => CaptureStation(
        json['module'] as String,
        json['station'] as String,
        farm: json['farm'] as String?,
        varieties: (json['variety_options'] as List<dynamic>? ?? const [])
            .map((item) => CaptureVariety.fromJson(item as Map<String, dynamic>))
            .toList(),
      );
}

class ApiService {
  static const _urlKey = 'server_url';
  static const _tokenKey = 'auth_token';
  // 10.0.2.2 = localhost de la PC visto desde el emulador Android.
  // Con celular por USB + adb reverse usa http://localhost:8000
  // En Wi-Fi usa la IP de tu PC, ej: http://192.168.1.50:8000
  static const defaultUrl = 'http://10.0.2.2:8000';

  static String? _token;
  /// Se llama cuando el servidor responde 401 (sesión vencida o desactivada).
  static void Function()? onUnauthorized;

  static Future<String> getBaseUrl() async {
    final p = await SharedPreferences.getInstance();
    return (p.getString(_urlKey) ?? defaultUrl).replaceAll(RegExp(r'/+$'), '');
  }

  static Future<void> setBaseUrl(String url) async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_urlKey, url.trim().replaceAll(RegExp(r'/+$'), ''));
  }

  static Future<bool> checkHealth() async {
    try {
      final base = await getBaseUrl();
      final r = await http
          .get(Uri.parse('$base/health'))
          .timeout(const Duration(seconds: 8));
      return r.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  // ── Sesión ──
  static Map<String, String> get _auth =>
      _token == null ? <String, String>{} : {'Authorization': 'Bearer $_token'};

  static Future<void> loadToken() async {
    final p = await SharedPreferences.getInstance();
    _token = p.getString(_tokenKey);
  }

  static Future<void> _clearToken() async {
    _token = null;
    final p = await SharedPreferences.getInstance();
    await p.remove(_tokenKey);
  }

  static String _detail(http.Response r) {
    try {
      final b = jsonDecode(utf8.decode(r.bodyBytes));
      if (b is Map && b['detail'] != null) return b['detail'].toString();
    } catch (_) {}
    return 'Error ${r.statusCode}';
  }

  static Future<void> _expired() async {
    await _clearToken();
    onUnauthorized?.call();
    throw Exception('Sesión vencida. Ingresa nuevamente.');
  }

  static Future<AppUser> login(String username, String password) async {
    final base = await getBaseUrl();
    final r = await http
        .post(
          Uri.parse('$base/api/auth/login'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'username': username.trim(), 'password': password}),
        )
        .timeout(const Duration(seconds: 20));
    if (r.statusCode != 200) throw Exception(_detail(r));
    final body = jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
    _token = body['token'] as String;
    final p = await SharedPreferences.getInstance();
    await p.setString(_tokenKey, _token!);
    return AppUser.fromJson(body['user'] as Map<String, dynamic>);
  }

  /// Devuelve el usuario si hay una sesión guardada y válida; si no, null.
  static Future<AppUser?> currentUser() async {
    if (_token == null) return null;
    try {
      final base = await getBaseUrl();
      final r = await http
          .get(Uri.parse('$base/api/auth/me'), headers: _auth)
          .timeout(const Duration(seconds: 10));
      if (r.statusCode == 200) {
        return AppUser.fromJson(jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>);
      }
      if (r.statusCode == 401) await _clearToken();
    } catch (_) {}
    return null;
  }

  static Future<void> logout() async {
    try {
      final base = await getBaseUrl();
      await http
          .post(Uri.parse('$base/api/auth/logout'), headers: _auth)
          .timeout(const Duration(seconds: 5));
    } catch (_) {}
    await _clearToken();
  }

  // ── Datos ──
  static Future<List<CaptureStation>> stations() async {
    final base = await getBaseUrl();
    final response = await http
        .get(Uri.parse('$base/api/stations?include_farm=true'), headers: _auth)
        .timeout(const Duration(seconds: 15));
    if (response.statusCode == 401) await _expired();
    if (response.statusCode != 200) throw Exception(_detail(response));
    final data = jsonDecode(utf8.decode(response.bodyBytes)) as List;
    return data.map((item) => CaptureStation.fromJson(item as Map<String, dynamic>)).toList();
  }

  static Future<DetectionRecord> detect(File image, {
    required String module, required String station,
    int? varietyId,
  }) async {
    final base = await getBaseUrl();
    final req = http.MultipartRequest('POST', Uri.parse('$base/api/detect'));
    req.headers.addAll(_auth);
    req.fields.addAll({'module': module, 'station': station});
    if (varietyId != null) req.fields['variety_id'] = varietyId.toString();
    req.files.add(await http.MultipartFile.fromPath('file', image.path));
    final streamed = await req.send().timeout(const Duration(seconds: 90));
    final res = await http.Response.fromStream(streamed);
    if (res.statusCode == 401) await _expired();
    if (res.statusCode != 200) throw Exception(_detail(res));
    return DetectionRecord.fromJson(
        jsonDecode(utf8.decode(res.bodyBytes)) as Map<String, dynamic>, base);
  }

  static Future<List<DetectionRecord>> history() async {
    final base = await getBaseUrl();
    final r = await http
        .get(Uri.parse('$base/api/detections?limit=100'), headers: _auth)
        .timeout(const Duration(seconds: 20));
    if (r.statusCode == 401) await _expired();
    if (r.statusCode != 200) throw Exception(_detail(r));
    final list = jsonDecode(utf8.decode(r.bodyBytes)) as List;
    return list
        .map((e) => DetectionRecord.fromJson(e as Map<String, dynamic>, base))
        .toList();
  }
}
