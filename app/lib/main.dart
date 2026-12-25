import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'models/models.dart';
import 'screens/driver_home_screen.dart';
import 'screens/onboarding_screen.dart';
import 'screens/teacher_home_screen.dart';
import 'state/app_controller.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(
    ChangeNotifierProvider(
      create: (_) => AppController()..init(),
      child: const SchoolVanApp(),
    ),
  );
}

class SchoolVanApp extends StatelessWidget {
  const SchoolVanApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'School Van Tracker',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        colorSchemeSeed: const Color(0xFFF59E0B), // School bus amber
        brightness: Brightness.light,
      ),
      home: const _RootRouter(),
    );
  }
}

class _RootRouter extends StatelessWidget {
  const _RootRouter();

  @override
  Widget build(BuildContext context) {
    final controller = context.watch<AppController>();
    if (!controller.initialized) {
      return const Scaffold(
        body: Center(
          child: CircularProgressIndicator(),
        ),
      );
    }
    if (!controller.isLoggedIn) {
      return const OnboardingScreen();
    }
    if (controller.device!.role == UserRole.driver) {
      return const DriverHomeScreen();
    }
    return const TeacherHomeScreen();
  }
}
