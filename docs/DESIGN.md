---
name: "Ariadne Digital Twin"
description: "Clean Apple-inspired light monochrome design system for the Ariadne multimodal freight disruption digital twin, keeping UI chrome neutral so map and delivery path semantics stand out."
---

## Overview

Ariadne is a reactive simulation-based digital twin prototype for African multimodal freight transport disruptions across the North-West Africa Corridor (111 hubs, 1,217 corridors, 1,000 synthetic shipments). The interface follows a calm, precision-engineered **Minimalism** and **Corporate / Modern** HIG-inspired aesthetic: crisp `#f5f5f7` canvas, pure `#ffffff` elevated cards with `#e5e5ea` hairline borders, translucent frosted-glass navigation, and strictly monochrome UI chrome so that map and delivery path semantics (blue hubs, green completed/origin, orange remaining/destination, red active disruption) command immediate visual attention.

## Colors

The UI chrome is strictly monochrome light/grey/black so that cartographic and simulation semantics remain unmistakable.

- **Monochrome Chrome:** `#f5f5f7` page background, `#ffffff` elevated cards, `#1d1d1f` crisp primary ink, `#6e6e73` muted secondary ink, and `#e5e5ea` / `#d2d2d7` hairline borders.
- **Map & Path Semantics:** `#0071e3` for standard network hubs, `#16a34a` for shipment origin and completed path, `#ea580c` for shipment destination and remaining path, and `#dc2626` strictly for active disruptions.

```yaml
colors:
  primary: "#1d1d1f"
  on-primary: "#ffffff"
  secondary: "#48484a"
  on-secondary: "#ffffff"
  surface: "#f5f5f7"
  on-surface: "#1d1d1f"
  on-surface-variant: "#6e6e73"
  surface-card: "#ffffff"
  on-surface-card: "#1d1d1f"
  surface-container: "#e5e5ea"
  on-surface-container: "#1d1d1f"
  surface-container-high: "#d1d1d6"
  on-surface-container-high: "#1d1d1f"
  outline: "#d2d2d7"
  outline-variant: "#e5e5ea"
  hub-blue: "#0071e3"
  on-hub-blue: "#ffffff"
  origin-green: "#16a34a"
  on-origin-green: "#272727"
  origin-tint: "#dcfce7"
  on-origin-tint: "#14532d"
  dest-orange: "#ea580c"
  on-dest-orange: "#212121"
  dest-tint: "#ffedd5"
  on-dest-tint: "#7c2d12"
  disruption-red: "#dc2626"
  on-disruption-red: "#ffffff"
  disruption-tint: "#fee2e2"
  on-disruption-tint: "#7f1d1d"
```

## Typography

The system pairs **Inter** (standing in on Google Fonts for the Apple Mac system font stack `-apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display"`) with **JetBrains Mono** (standing in for `"SF Mono", ui-monospace`) for shipment IDs, hub coordinates, simulation hours, metrics, and tabular financial figures. All numeric columns and KPIs use `tabular-nums`.

```yaml
typography:
  display-lg:
    fontFamily: "Inter"
    fontSize: 36px
    fontWeight: 700
    lineHeight: 42px
    letterSpacing: -0.75px
  display-lg-mobile:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.5px
  headline-lg:
    fontFamily: "Inter"
    fontSize: 24px
    fontWeight: 600
    lineHeight: 30px
    letterSpacing: -0.4px
  headline-md:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.2px
  title-md:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: -0.1px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  label-sm:
    fontFamily: "Inter"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.2px
  mono-md:
    fontFamily: "JetBrains Mono"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

A **Fixed-Max-Width Fluid Grid** (max 1440px centered) with 24px page margins and 16px–20px card gutters. The Simulator page uses a fixed 320px left control rail paired with a fluid main workspace (`grid-cols-[320px_1fr]` on desktop, collapsing to single column on smaller viewports).

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 20px
  gutter-xl: 24px
  section: 32px
  page-margin: 24px
```

## Elevation & Depth

Elevation relies on **Clean Tonal Layering + Hairline Borders + Soft Ambient Shadows**. The `#f5f5f7` ground recedes behind `#ffffff` cards framed by `1px solid #e5e5ea` borders and soft diffused shadows (`0 2px 12px rgba(0, 0, 0, 0.04)`). The sticky top navigation bar uses macOS-style frosted glass (`rgba(255, 255, 255, 0.78)` with `backdrop-filter: blur(20px) saturate(180%)`).

## Shapes

Generous rounded corners throughout: `16px`–`18px` for elevated cards and panels, `12px` for inputs, dropdowns, and primary action buttons, and `9999px` pill geometry for top navigation tabs, policy selectors, and status badges.

```yaml
rounded:
  sm: 8px
  DEFAULT: 12px
  md: 12px
  lg: 16px
  xl: 18px
  full: 9999px
```

## Motion & Micro-interaction

Buttons and interactive cards lift subtly on hover (`translateY(-1px)`) with a smooth background shift, and compress on active click (`scale(0.98)`). Page switches fade in smoothly (`opacity` + subtle `4px` upward settle) over `180ms`.

```yaml
motion:
  state-change:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-enter:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  button-press:
    duration: 100ms
    delay: 0ms
    timingFunction: ease-out
```

## Voice & Content Strategy

- **Tone:** Concise, technical, and empirical—written for logistics researchers and supply-chain analysts.
- **Capitalisation:** Title Case for page titles and navigation pills; Sentence case for descriptions and methodology notes.
- **Numbers:** Tabular numerals everywhere; delays in hours (`5.56 h`), costs in USD (`$12,480`), percentages with one decimal (`-97.8%`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
