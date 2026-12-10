import 'dart:io';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import 'api_service.dart';

Color catColor(String c) => c == 'condicion'
    ? Colors.red.shade700
    : c == 'sano'
        ? Colors.green.shade700
        : Colors.orange.shade800;

String fmtDate(DateTime d) {
  String t(int n) => n.toString().padLeft(2, '0');
  return '${t(d.day)}/${t(d.month)}/${d.year} ${t(d.hour)}:${t(d.minute)}';
}

// ───────────────────────── Detectar ─────────────────────────
class CaptureScreen extends StatefulWidget {
  final Future<List<CaptureStation>> Function() loadStations;
  const CaptureScreen({super.key, this.loadStations = ApiService.stations});
  @override
  State<CaptureScreen> createState() => _CaptureScreenState();
}

class _CaptureScreenState extends State<CaptureScreen> {
  final _picker = ImagePicker();
  List<CaptureStation> _stations = [];
  String? _module;
  String? _station;
  int? _varietyId;
  bool _loadingStations = false;
  String? _stationError;
  File? _photo;
  DetectionRecord? _result;
  bool _loading = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _refreshStations();
  }

  Future<void> _refreshStations() async {
    if (_loadingStations) return;
    setState(() {
      _loadingStations = true;
      _stationError = null;
    });
    try {
      final stations = await widget.loadStations();
      if (!mounted) return;
      setState(() {
        _stations = stations;
        if (!_stations.any((entry) => entry.module == _module)) _module = null;
        if (!_stations.any((entry) => entry.module == _module && entry.station == _station)) {
          _station = null;
        }
        if (!_stations.any((entry) => entry.module == _module &&
            entry.varieties.any((variety) => variety.id == _varietyId))) {
          _varietyId = null;
        }
      });
    } catch (_) {
      if (!mounted) return;
      setState(() => _stationError = 'No se pudieron cargar las casetas disponibles.');
    } finally {
      if (mounted) setState(() => _loadingStations = false);
    }
  }

  Future<void> _pick(ImageSource source) async {
    final module = _module;
    final station = _station;
    final varietyId = _varietyId;
    if (_loading || _loadingStations || _stationError != null || module == null || station == null) return;
    FocusScope.of(context).unfocus();
    setState(() => _loading = true);
    try {
      final x = await _picker.pickImage(
          source: source, imageQuality: 85, maxWidth: 1920, maxHeight: 1920);
      if (x == null || !mounted) return;
      setState(() {
        _photo = File(x.path);
        _result = null;
        _error = null;
      });
      final r = await ApiService.detect(
        _photo!, module: module, station: station, varietyId: varietyId,
      );
      if (!mounted) return;
      setState(() => _result = r);
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = e.toString().replaceFirst('Exception: ', ''));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Widget _locationSelect({
    required String label,
    required String? value,
    required Set<String> options,
    required ValueChanged<String?>? onChanged,
  }) {
    return InputDecorator(
      decoration: InputDecoration(labelText: label, border: const OutlineInputBorder()),
      child: DropdownButtonHideUnderline(
        child: DropdownButton<String>(
          value: value,
          hint: const Text('Elegir'),
          isDense: true,
          isExpanded: true,
          items: options.map((code) => DropdownMenuItem(
            value: code, child: Text(code, overflow: TextOverflow.ellipsis),
          )).toList(),
          onChanged: options.isEmpty ? null : onChanged,
        ),
      ),
    );
  }

  Widget _varietySelect(List<CaptureVariety> varieties, {required bool enabled}) {
    return InputDecorator(
      decoration: const InputDecoration(
        labelText: 'Variedad',
        border: OutlineInputBorder(),
      ),
      child: DropdownButtonHideUnderline(
        child: DropdownButton<int>(
          value: _varietyId,
          hint: const Text('Sin especificar'),
          isDense: true,
          isExpanded: true,
          items: [
            const DropdownMenuItem<int>(child: Text('Sin especificar')),
            for (final variety in varieties)
              DropdownMenuItem<int>(
                value: variety.id,
                child: Text(variety.name, overflow: TextOverflow.ellipsis),
              ),
          ],
          onChanged: enabled ? (value) => setState(() => _varietyId = value) : null,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final locationsReady = !_loading && !_loadingStations && _stationError == null;
    final modulesAvailable = _stations.isNotEmpty;
    final captureReady = locationsReady && _module != null && _station != null;
    final moduleStations = _stations.where((entry) => entry.module == _module);
    final moduleLocation = moduleStations.isEmpty ? null : moduleStations.first;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Text('Ubicación de la captura', style: theme.textTheme.titleMedium),
            TextButton.icon(
              onPressed: _loading || _loadingStations ? null : _refreshStations,
              icon: const Icon(Icons.refresh),
              label: const Text('Actualizar'),
            ),
          ],
        ),
        if (_loadingStations) const LinearProgressIndicator(),
        if (_stationError != null) Text(_stationError!, style: TextStyle(color: theme.colorScheme.error)),
        if (locationsReady && _stations.isEmpty)
          const Text('Todavía no hay casetas disponibles. Pide al administrador que habilite una.'),
        const SizedBox(height: 12),
        Row(children: [
          Expanded(child: _locationSelect(
            label: 'Módulo',
            value: _module,
            options: _stations.map((entry) => entry.module).toSet(),
            onChanged: locationsReady && modulesAvailable ? (value) => setState(() {
              _module = value;
              _station = null;
              _varietyId = null;
            }) : null,
          )),
          const SizedBox(width: 12),
          Expanded(child: _locationSelect(
            label: 'Caseta',
            value: _station,
            options: moduleStations.map((entry) => entry.station).toSet(),
            onChanged: locationsReady && _module != null ? (value) => setState(() => _station = value) : null,
          )),
        ]),
        if (moduleLocation != null && !_loadingStations && _stationError == null) ...[
          const SizedBox(height: 12),
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(moduleLocation.farm ?? 'Módulo sin fundo asignado',
                      style: theme.textTheme.titleSmall),
                  if (moduleLocation.farm != null) ...[
                    const SizedBox(height: 10),
                    if (moduleLocation.varieties.isEmpty)
                      const Text('Este fundo aún no tiene variedades registradas.')
                    else
                      _varietySelect(moduleLocation.varieties, enabled: locationsReady),
                  ],
                ],
              ),
            ),
          ),
        ],
        const SizedBox(height: 12),
        Row(children: [
          Expanded(
            child: FilledButton.icon(
              onPressed: captureReady ? () => _pick(ImageSource.camera) : null,
              icon: const Icon(Icons.photo_camera),
              label: const Text('Tomar foto'),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: OutlinedButton.icon(
              onPressed: captureReady ? () => _pick(ImageSource.gallery) : null,
              icon: const Icon(Icons.photo_library),
              label: const Text('Galería'),
            ),
          ),
        ]),
        const SizedBox(height: 16),
        if (_loading) ...[
          if (_photo != null) ClipRRect(borderRadius: BorderRadius.circular(12), child: Image.file(_photo!)),
          const SizedBox(height: 16),
          const Center(child: CircularProgressIndicator()),
          const SizedBox(height: 8),
          const Center(child: Text('Analizando imagen...')),
        ] else if (_error != null)
          Card(
            color: theme.colorScheme.errorContainer,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Text('No se pudo analizar: $_error\n\nRevisa la URL del servidor en Ajustes.',
                  style: TextStyle(color: theme.colorScheme.onErrorContainer)),
            ),
          )
        else if (_result != null)
          _ResultView(record: _result!)
        else
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 48),
            child: Center(
              child: Text(
                'Fotografía la fruta cosechada (sobre fondo liso)\npara detectar defectos de calidad y condición.',
                textAlign: TextAlign.center,
              ),
            ),
          ),
      ],
    );
  }
}

class _ResultView extends StatelessWidget {
  final DetectionRecord record;
  const _ResultView({required this.record});

  @override
  Widget build(BuildContext context) {
    final has = record.defectCount > 0;
    final color = !has
        ? Colors.green.shade700
        : (record.conditionCount > 0 ? Colors.red.shade700 : Colors.orange.shade800);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      ClipRRect(
        borderRadius: BorderRadius.circular(12),
        child: Image.network(record.annotatedUrl, fit: BoxFit.cover,
            errorBuilder: (_, __, ___) => const SizedBox(height: 120, child: Center(child: Icon(Icons.broken_image)))),
      ),
      const SizedBox(height: 12),
      Row(children: [
        Icon(has ? Icons.warning_amber_rounded : Icons.check_circle, color: color),
        const SizedBox(width: 8),
        Expanded(
          child: Text(has ? 'Defectos detectados (${record.defectCount})' : 'Sin defectos detectados',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold, color: color)),
        ),
      ]),
      const SizedBox(height: 8),
      if (record.varietyName != null) Text('Variedad: ${record.varietyName}'),
      Wrap(spacing: 8, runSpacing: 4, children: [
        for (final g in record.groups)
          Chip(
            avatar: CircleAvatar(radius: 6, backgroundColor: catColor(g.category)),
            label: Text('${g.display} × ${g.count}'),
          ),
      ]),
      const SizedBox(height: 4),
      const Text('Guardado y visible en el dashboard.', style: TextStyle(fontSize: 12)),
    ]);
  }
}

// ───────────────────────── Historial ─────────────────────────
class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key});
  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  late Future<List<DetectionRecord>> _future = ApiService.history();

  Future<void> _refresh() async {
    setState(() => _future = ApiService.history());
    await _future.catchError((_) => <DetectionRecord>[]);
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<List<DetectionRecord>>(
      future: _future,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (snap.hasError) {
          return Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                const Icon(Icons.cloud_off, size: 48),
                const SizedBox(height: 8),
                const Text('No se pudo conectar al servidor.\nRevisa Ajustes.', textAlign: TextAlign.center),
                const SizedBox(height: 12),
                FilledButton(onPressed: _refresh, child: const Text('Reintentar')),
              ]),
            ),
          );
        }
        final items = snap.data!;
        if (items.isEmpty) return const Center(child: Text('Aún no hay registros.'));
        return RefreshIndicator(
          onRefresh: _refresh,
          child: ListView.separated(
            itemCount: items.length,
            separatorBuilder: (_, __) => const Divider(height: 1),
            itemBuilder: (_, i) {
              final it = items[i];
              final has = it.defectCount > 0;
              final tileColor = !has
                  ? Colors.green.shade700
                  : (it.conditionCount > 0 ? Colors.red.shade700 : Colors.orange.shade800);
              final detail = it.groups.map((g) => '${g.display}×${g.count}').join(', ');
              final lugar = it.module.isEmpty
                  ? 'Sin módulo ni caseta asignados'
                  : 'Módulo ${it.module} · Caseta ${it.station}';
              return ListTile(
                leading: ClipRRect(
                  borderRadius: BorderRadius.circular(8),
                  child: Image.network(it.annotatedUrl, width: 56, height: 56, fit: BoxFit.cover,
                      errorBuilder: (_, __, ___) => const SizedBox(width: 56, height: 56, child: Icon(Icons.broken_image))),
                ),
                title: Text(has ? 'Defectos (${it.defectCount})' : 'Sin defectos',
                    style: TextStyle(color: tileColor, fontWeight: FontWeight.w600)),
                subtitle: Text([
                  fmtDate(it.createdAt),
                  lugar,
                  if (it.varietyName != null) 'Variedad: ${it.varietyName}',
                  if (detail.isNotEmpty) detail,
                ].join('\n')),
                isThreeLine: true,
                onTap: () => showDialog(
                  context: context,
                  builder: (_) => Dialog(
                    child: SingleChildScrollView(
                      child: Padding(padding: const EdgeInsets.all(12), child: _ResultView(record: it)),
                    ),
                  ),
                ),
              );
            },
          ),
        );
      },
    );
  }
}

// ───────────────────────── Ajustes ─────────────────────────
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});
  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final _url = TextEditingController();
  String? _status;

  @override
  void initState() {
    super.initState();
    ApiService.getBaseUrl().then((v) {
      if (mounted) _url.text = v;
    });
  }

  @override
  void dispose() {
    _url.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    await ApiService.setBaseUrl(_url.text);
    setState(() => _status = 'Probando conexión...');
    final ok = await ApiService.checkHealth();
    if (!mounted) return;
    setState(() => _status = ok ? '✅ Conectado correctamente' : '❌ No se pudo conectar');
  }

  @override
  Widget build(BuildContext context) {
    return ListView(padding: const EdgeInsets.all(16), children: [
      const Text('URL del servidor', style: TextStyle(fontWeight: FontWeight.bold)),
      const SizedBox(height: 8),
      TextField(
        controller: _url,
        keyboardType: TextInputType.url,
        decoration: const InputDecoration(border: OutlineInputBorder(), hintText: 'http://192.168.1.50:8000'),
      ),
      const SizedBox(height: 12),
      FilledButton(onPressed: _save, child: const Text('Guardar y probar')),
      if (_status != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text(_status!)),
      const SizedBox(height: 24),
      const Text('Emulador Android: http://10.0.2.2:8000\nCelular por USB (adb reverse): http://localhost:8000\nCelular por Wi-Fi: IP de tu PC en la misma red.'),
    ]);
  }
}
