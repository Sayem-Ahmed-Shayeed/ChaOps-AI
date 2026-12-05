// Copied from the reel-inspiration skill: library/flutter_motion/lib/src/motion_tokens.dart.
import 'package:flutter/widgets.dart';

/// Durations and curves measured frame by frame from Flutter UI reels recorded at 30 fps,
/// so one frame is about 33 ms. Each value names the reel and frames it came from.
abstract final class MotionTokens {
  /// One frame of a 30 fps screen recording.
  static const Duration frame = Duration(microseconds: 33333);

  /// A small control changing state, or a tick growing from a dot
  /// (flutteryourway DgAnPIVN1wL f126–130: 5 frames).
  static const Duration short = Duration(milliseconds: 150);

  /// A detail fading in.
  static const Duration medium = Duration(milliseconds: 250);

  /// A larger surface moving.
  static const Duration long = Duration(milliseconds: 400);

  /// A number counting up (flutteryourway DgFXRzhNsYQ f168–200: 24 frames, ease-out cubic).
  static const Duration count = Duration(milliseconds: 800);

  /// Between details that follow a result (same reel: 1–2 frames apart).
  static const Duration stagger = Duration(milliseconds: 60);

  /// One page fading through to the next (zain_dev_ DTIKu-ojZz1 f394–400: 5 frames).
  static const Duration fadeThrough = Duration(milliseconds: 170);

  /// Between items popping in (basit.codes DgANSTtsJ_z f330–341: 4 frames apart).
  static const Duration popStagger = Duration(milliseconds: 130);

  /// A line of text coming in from blur (flutteryourway DfzTlDkN-BA f189–197: 4 frames).
  static const Duration blurIn = Duration(milliseconds: 130);

  /// A circle opening onto the next screen (flutteryourway DgAnPIVN1wL f208–214: 6 frames).
  static const Duration circleReveal = Duration(milliseconds: 200);

  /// A card tipping back as it docks into a header (zain_dev_ DfU9WsROkmL f88–95: 7 frames).
  static const Duration dock = Duration(milliseconds: 230);

  /// A route line drawing to its current point (flutteryourway DfzTlDkN-BA f186–193).
  static const Duration pathDraw = Duration(milliseconds: 230);

  /// Something flying into the cart (zain_dev_ DgMj4A2O1BL f413–421: 8 frames).
  static const Duration fly = Duration(milliseconds: 270);

  /// A page springing back after a pull (basit.codes DfC8r7qOqMN f96–103: 8 frames).
  static const Duration springBack = Duration(milliseconds: 270);

  /// A cover turning open like a book (flutteryourway DgKeZe5tAaY f103–118: 15 frames).
  static const Duration pageTurn = Duration(milliseconds: 500);

  /// A shutter flash coming up: 2 frames (flutteryourway DgFXRzhNsYQ f58–60).
  static const Duration flashIn = Duration(milliseconds: 65);

  /// A shutter flash dying away: 6 frames (same reel, f61–66).
  static const Duration flashOut = Duration(milliseconds: 200);

  /// A button filling while it works (zain_dev_ DgMj4A2O1BL f413–434: 22 frames).
  static const Duration fill = Duration(milliseconds: 730);

  /// Fast, then settling: count-ups and things growing in.
  static const Curve settle = Curves.easeOutCubic;

  /// Material's emphasized decelerate: things arriving.
  static const Curve enter = Cubic(0.05, 0.7, 0.1, 1);

  /// Material's emphasized accelerate: things leaving.
  static const Curve exit = Cubic(0.3, 0, 0.8, 0.15);

  /// A pop with about 10% overshoot.
  static const Curve pop = Curves.easeOutBack;
}

/// Whether the system asks for less motion. False when there is no [MediaQuery].
bool reduceMotion(BuildContext context) => MediaQuery.maybeDisableAnimationsOf(context) ?? false;

/// [duration], or zero when the system asks for less motion.
Duration motionDuration(BuildContext context, Duration duration) =>
    reduceMotion(context) ? Duration.zero : duration;
