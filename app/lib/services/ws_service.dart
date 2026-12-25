import 'dart:async';
import 'dart:convert';

import 'package:web_socket_channel/web_socket_channel.dart';

typedef WsMessageHandler = void Function(Map<String, dynamic> message);

class WsService {
  WebSocketChannel? _channel;
  StreamSubscription? _subscription;
  Timer? _reconnectTimer;
  Timer? _pingTimer;
  bool _disposed = false;
  bool _connected = false;
  int _backoffSeconds = 2;

  String? _baseUrl;
  String? _token;
  WsMessageHandler? onMessage;
  void Function(bool connected)? onConnectionChange;

  bool get isConnected => _connected;

  void connect({
    required String baseUrl,
    required String token,
    required WsMessageHandler onMessage,
    void Function(bool connected)? onConnectionChange,
  }) {
    _baseUrl = baseUrl;
    _token = token;
    this.onMessage = onMessage;
    this.onConnectionChange = onConnectionChange;
    _disposed = false;
    _backoffSeconds = 2;
    _openSocket();
  }

  String _buildWsUrl(String baseUrl, String token) {
    final uri = Uri.parse(baseUrl);
    final wsScheme = uri.scheme == 'https' ? 'wss' : 'ws';
    final wsUri = uri.replace(
      scheme: wsScheme,
      path: '${uri.path.replaceAll(RegExp(r'/+$'), '')}/ws',
      queryParameters: {'token': token},
    );
    return wsUri.toString();
  }

  Future<void> _openSocket() async {
    _closeCurrent();
    if (_disposed || _baseUrl == null || _token == null) return;

    try {
      final url = _buildWsUrl(_baseUrl!, _token!);
      final channel = WebSocketChannel.connect(Uri.parse(url));
      _channel = channel;

      await channel.ready;
      _setConnected(true);
      _backoffSeconds = 2;

      _pingTimer?.cancel();
      _pingTimer = Timer.periodic(const Duration(seconds: 25), (_) {
        try {
          _channel?.sink.add(jsonEncode({'type': 'ping'}));
        } catch (_) {}
      });

      _subscription = channel.stream.listen(
        (raw) {
          if (raw is String) {
            try {
              final decoded = jsonDecode(raw);
              if (decoded is Map<String, dynamic>) {
                onMessage?.call(decoded);
              }
            } catch (_) {}
          }
        },
        onError: (_) => _scheduleReconnect(),
        onDone: () => _scheduleReconnect(),
        cancelOnError: true,
      );
    } catch (_) {
      _scheduleReconnect();
    }
  }

  void _setConnected(bool value) {
    if (_connected == value) return;
    _connected = value;
    onConnectionChange?.call(value);
  }

  void _scheduleReconnect() {
    _closeCurrent();
    _setConnected(false);
    if (_disposed) return;

    _reconnectTimer?.cancel();
    final delay = _backoffSeconds;
    _backoffSeconds = (_backoffSeconds * 2).clamp(2, 20);
    _reconnectTimer = Timer(Duration(seconds: delay), _openSocket);
  }

  void _closeCurrent() {
    _pingTimer?.cancel();
    _pingTimer = null;
    _subscription?.cancel();
    _subscription = null;
    try {
      _channel?.sink.close();
    } catch (_) {}
    _channel = null;
  }

  void disconnect() {
    _disposed = true;
    _reconnectTimer?.cancel();
    _reconnectTimer = null;
    _closeCurrent();
    _setConnected(false);
  }
}
