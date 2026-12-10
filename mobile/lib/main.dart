import 'package:flutter/material.dart';

import 'api_service.dart';
import 'login_screen.dart';
import 'screens.dart';

void main() => runApp(const BlueberryApp());

class BlueberryApp extends StatelessWidget {
  const BlueberryApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Calidad de Arándanos',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(colorSchemeSeed: const Color(0xFF4B3F8F), useMaterial3: true),
      darkTheme: ThemeData(colorSchemeSeed: const Color(0xFF4B3F8F), brightness: Brightness.dark, useMaterial3: true),
      home: const AuthGate(),
    );
  }
}

/// Muestra el login o la app según haya una sesión válida.
class AuthGate extends StatefulWidget {
  const AuthGate({super.key});
  @override
  State<AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends State<AuthGate> {
  AppUser? _user;
  bool _checking = true;

  @override
  void initState() {
    super.initState();
    ApiService.onUnauthorized = () {
      if (mounted) setState(() => _user = null);
    };
    _init();
  }

  Future<void> _init() async {
    await ApiService.loadToken();
    final u = await ApiService.currentUser();
    if (!mounted) return;
    setState(() {
      _user = u;
      _checking = false;
    });
  }

  Future<void> _logout() async {
    await ApiService.logout();
    if (mounted) setState(() => _user = null);
  }

  @override
  Widget build(BuildContext context) {
    if (_checking) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    if (_user == null) {
      return LoginScreen(onLoggedIn: (u) => setState(() => _user = u));
    }
    return HomeShell(user: _user!, onLogout: _logout);
  }
}

class HomeShell extends StatefulWidget {
  final AppUser user;
  final Future<void> Function() onLogout;
  const HomeShell({super.key, required this.user, required this.onLogout});
  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _index = 0;
  static const _titles = ['Detectar defectos', 'Historial', 'Ajustes'];

  @override
  Widget build(BuildContext context) {
    // Se recrea la pantalla de historial al entrar para refrescar datos.
    final pages = <Widget>[
      const CaptureScreen(),
      _index == 1 ? const HistoryScreen() : const SizedBox.shrink(),
      const SettingsScreen(),
    ];
    return Scaffold(
      appBar: AppBar(
        toolbarHeight: 64,
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('🫐 ${_titles[_index]}'),
            Text(widget.user.fullName,
                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w400)),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Cerrar sesión',
            icon: const Icon(Icons.logout),
            onPressed: widget.onLogout,
          ),
        ],
      ),
      body: SafeArea(child: IndexedStack(index: _index, children: pages)),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (i) => setState(() => _index = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.photo_camera), label: 'Detectar'),
          NavigationDestination(icon: Icon(Icons.dashboard), label: 'Historial'),
          NavigationDestination(icon: Icon(Icons.settings), label: 'Ajustes'),
        ],
      ),
    );
  }
}
