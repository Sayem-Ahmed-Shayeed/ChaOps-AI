import 'package:chaops_oncall/shared/chat_head.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

const _channelName = 'chaops/chat_head';
const _channel = MethodChannel(_channelName);
const _codec = StandardMethodCodec();

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  late List<MethodCall> calls;
  late Object? Function(MethodCall) answer;

  setUp(() {
    calls = [];
    answer = (_) => null;
    messenger.setMockMethodCallHandler(_channel, (call) async {
      calls.add(call);
      return answer(call);
    });
  });

  tearDown(() {
    messenger.setMockMethodCallHandler(_channel, null);
    debugDefaultTargetPlatformOverride = null;
  });

  test('update sends the count and the title', () async {
    final head = ChatHead(channel: _channel);
    await head.update(2, 'INC-0001: a fix waits for your approval');

    expect(calls, hasLength(1));
    expect(calls.single.method, 'update');
    expect(calls.single.arguments, {'count': 2, 'title': 'INC-0001: a fix waits for your approval'});
  });

  test('update sends a change only, not the same values again', () async {
    final head = ChatHead(channel: _channel);
    await head.update(1, 'A');
    await head.update(1, 'A');
    await head.update(0, '');

    expect(calls.map((c) => c.arguments), [
      {'count': 1, 'title': 'A'},
      {'count': 0, 'title': ''},
    ]);
  });

  test('show is sent as show, and a failed show is reported, not thrown', () async {
    final head = ChatHead(channel: _channel);
    expect(await head.show(), isTrue);
    expect(calls.single.method, 'show');
    expect(head.lastError, isNull);

    answer = (_) => throw PlatformException(code: 'chat_head_failed', message: 'no window token');
    calls.clear();
    expect(await head.show(), isFalse);
    expect(head.lastError, 'no window token');
  });

  test('hide is sent as hide', () async {
    final head = ChatHead(channel: _channel);
    await head.hide();
    expect(calls.single.method, 'hide');
  });

  test('nothing is sent on a non-Android platform', () async {
    debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
    final head = ChatHead(channel: _channel);

    await head.update(3, 'x');
    expect(await head.show(), isFalse);
    await head.hide();
    expect(await head.canDrawOverlays(), isFalse);
    expect(calls, isEmpty);
    expect(ChatHead.supported, isFalse);
  });

  test('a tap on the bubble calls onOpenInbox, a close calls onClosed', () async {
    var opened = 0;
    var closed = 0;
    final head = ChatHead(channel: _channel)
      ..onOpenInbox = (() {
        opened++;
      })
      ..onClosed = (() {
        closed++;
      });

    await messenger.handlePlatformMessage(
      _channelName,
      _codec.encodeMethodCall(const MethodCall('openInbox')),
      (_) {},
    );
    await messenger.handlePlatformMessage(
      _channelName,
      _codec.encodeMethodCall(const MethodCall('bubbleClosed')),
      (_) {},
    );

    expect(opened, 1);
    expect(closed, 1);
    expect(head, isNotNull);
  });
}
