import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:arandanos_plagas/api_service.dart';
import 'package:arandanos_plagas/main.dart';
import 'package:arandanos_plagas/screens.dart';

void main() {
  testWidgets('El ingreso ofrece el código de trabajador', (tester) async {
    SharedPreferences.setMockInitialValues({});
    await tester.pumpWidget(const BlueberryApp());
    await tester.pumpAndSettle();
    expect(find.text('Código de trabajador o usuario'), findsOneWidget);
    expect(find.text('Ingresar'), findsOneWidget);
  });

  testWidgets('Filtra casetas por módulo y requiere elegir ambos', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: CaptureScreen(
      loadStations: () async => const [
        CaptureStation('M-1', 'C-1'),
        CaptureStation('M-1', 'C-2'),
        CaptureStation('M-2', 'C-3'),
      ],
    ))));
    await tester.pumpAndSettle();
    expect(find.textContaining('Lote'), findsNothing);
    final selects = find.byType(DropdownButton<String>);
    DropdownButton<String> module() => tester.widget(selects.first);
    DropdownButton<String> station() => tester.widget(selects.last);
    FilledButton camera() => tester.widget(find.ancestor(
      of: find.text('Tomar foto'),
      matching: find.byWidgetPredicate((widget) => widget is FilledButton),
    ));
    expect(station().onChanged, isNull);
    expect(camera().onPressed, isNull);
    module().onChanged!('M-1');
    await tester.pump();
    expect(station().items!.map((item) => item.value), ['C-1', 'C-2']);
    station().onChanged!('C-1');
    await tester.pump();
    expect(camera().onPressed, isNotNull);
    module().onChanged!('M-2');
    await tester.pump();
    expect(station().value, isNull);
    expect(station().items!.single.value, 'C-3');
    expect(camera().onPressed, isNull);
  });

  testWidgets('Explica cuando todavía no hay casetas', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: CaptureScreen(
      loadStations: () async => [],
    ))));
    await tester.pumpAndSettle();
    expect(find.textContaining('Todavía no hay casetas disponibles'), findsOneWidget);
  });

  testWidgets('Permite elegir una variedad del fundo y conserva su selección al actualizar', (tester) async {
    var varietyName = 'Variedad inicial';
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: CaptureScreen(
      loadStations: () async => [
        CaptureStation('A', '1', farm: 'Fundo Achirana', varieties: [
          CaptureVariety(1, varietyName),
          const CaptureVariety(2, 'Variedad dos'),
        ]),
        const CaptureStation('B', '1', farm: 'Fundo Papito'),
        const CaptureStation('C', '1'),
        const CaptureStation('D', '1', farm: 'Fundo Papito', varieties: [
          CaptureVariety(3, 'Variedad tres'),
        ]),
      ],
    ))));
    await tester.pumpAndSettle();
    final module = find.byType(DropdownButton<String>).first;
    final variety = find.byType(DropdownButton<int>);
    DropdownButton<int> varietyMenu() => tester.widget(variety);
    expect(variety, findsNothing);
    tester.widget<DropdownButton<String>>(module).onChanged!('A');
    await tester.pump();
    expect(find.text('Fundo Achirana'), findsOneWidget);
    expect(varietyMenu().items!.map((item) => item.value), [null, 1, 2]);
    await tester.tap(variety);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Variedad inicial').last);
    await tester.pumpAndSettle();
    expect(varietyMenu().value, 1);

    varietyName = 'Variedad editada';
    await tester.tap(find.text('Actualizar'));
    await tester.pumpAndSettle();
    expect(varietyMenu().value, 1);
    expect(find.text('Variedad editada'), findsOneWidget);

    tester.widget<DropdownButton<String>>(module).onChanged!('D');
    await tester.pump();
    expect(varietyMenu().value, isNull);
    expect(varietyMenu().items!.map((item) => item.value), [null, 3]);

    tester.widget<DropdownButton<String>>(module).onChanged!('B');
    await tester.pump();
    expect(find.text('Fundo Papito'), findsOneWidget);
    expect(find.text('Este fundo aún no tiene variedades registradas.'), findsOneWidget);
    expect(variety, findsNothing);

    tester.widget<DropdownButton<String>>(module).onChanged!('C');
    await tester.pump();
    expect(find.text('Módulo sin fundo asignado'), findsOneWidget);
  });

  test('Conserva el historial anterior sin módulo o caseta', () {
    final record = DetectionRecord.fromJson({
      'id': 1,
      'created_at': '2026-12-01T12:00:00+00:00',
      'lote': 'Histórico',
      'defect_count': 0,
      'condition_count': 0,
      'quality_count': 0,
      'annotated_url': '/uploads/test.jpg',
      'detections': [],
    }, 'http://localhost:8000');
    expect(record.module, isEmpty);
    expect(record.station, isEmpty);
    expect(record.varietyName, isNull);
  });
}
