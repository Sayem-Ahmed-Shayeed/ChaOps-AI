// The web app's brand sheet (web/src/index.css): mist page, white cards, pine panels, leaf greens,
// chai for "waiting for a person", red for errors and SEV-1. Dark mode swaps the scales, not pine.

import 'package:flutter/material.dart';

/// Colours that stay the same in both themes, like the web's live panels.
abstract final class Brand {
  static const pine = Color(0xFF0F3529);
  static const snow = Color(0xFFFFFFFF);
  static const mint = Color(0xFF8CB8A2);
  static const bud = Color(0xFFC6F36D);
  static const ochre = Color(0xFFDCBD68);
  static const alarm = Color(0xFFFCA5A5);
  static const mono = 'monospace';
}

/// The page behind the cards: mist in light, a deep green-black in dark.
Color pageColor(Brightness b) => b == Brightness.light ? const Color(0xFFE7ECE9) : const Color(0xFF0C110E);

/// The colour for a severity label: red for SEV-1, chai for SEV-2, quiet for the rest.
Color severityColor(ColorScheme scheme, String? severity) => switch (severity) {
      'SEV-1' => scheme.error,
      'SEV-2' => scheme.tertiary,
      _ => scheme.onSurfaceVariant,
    };

const lightScheme = ColorScheme(
  brightness: Brightness.light,
  primary: Brand.pine,
  onPrimary: Brand.snow,
  primaryContainer: Color(0xFFDBE8E1),
  onPrimaryContainer: Brand.pine,
  secondary: Color(0xFF2A654D),
  onSecondary: Brand.snow,
  secondaryContainer: Color(0xFFEEF4F1),
  onSecondaryContainer: Color(0xFF154536),
  tertiary: Color(0xFF9A6F20),
  onTertiary: Brand.snow,
  tertiaryContainer: Color(0xFFF5ECD0),
  onTertiaryContainer: Color(0xFF5F441A),
  error: Color(0xFFB91C1C),
  onError: Brand.snow,
  errorContainer: Color(0xFFFEE2E2),
  onErrorContainer: Color(0xFF7F1D1D),
  surface: Brand.snow,
  onSurface: Color(0xFF18201C),
  onSurfaceVariant: Color(0xFF5F6B65),
  surfaceContainerLowest: Brand.snow,
  surfaceContainerLow: Color(0xFFF6F8F7),
  surfaceContainer: Color(0xFFEEF1EF),
  surfaceContainerHigh: Color(0xFFE2E7E4),
  surfaceContainerHighest: Color(0xFFCDD4D0),
  outline: Color(0xFF9AA59F),
  outlineVariant: Color(0xFFE2E7E4),
);

const darkScheme = ColorScheme(
  brightness: Brightness.dark,
  primary: Color(0xFF8CC4A6),
  onPrimary: Color(0xFF0A241C),
  primaryContainer: Color(0xFF1E3A2D),
  onPrimaryContainer: Color(0xFFC6E6D3),
  secondary: Color(0xFF6AA888),
  onSecondary: Color(0xFF0A241C),
  secondaryContainer: Color(0xFF15291F),
  onSecondaryContainer: Color(0xFFC6E6D3),
  tertiary: Color(0xFFD8B05C),
  onTertiary: Color(0xFF1F1A10),
  tertiaryContainer: Color(0xFF3D3119),
  onTertiaryContainer: Color(0xFFECD4A0),
  error: Color(0xFFF87171),
  onError: Color(0xFF2A1515),
  errorContainer: Color(0xFF3A1A1A),
  onErrorContainer: Color(0xFFFECACA),
  surface: Color(0xFF151B18),
  onSurface: Color(0xFFEEF2F0),
  onSurfaceVariant: Color(0xFFA7B1AC),
  surfaceContainerLowest: Color(0xFF121815),
  surfaceContainerLow: Color(0xFF1A211D),
  surfaceContainer: Color(0xFF1A211D),
  surfaceContainerHigh: Color(0xFF262E2A),
  surfaceContainerHighest: Color(0xFF36403B),
  outline: Color(0xFF5F6A65),
  outlineVariant: Color(0xFF262E2A),
);
