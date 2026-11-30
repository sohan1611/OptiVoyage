import {
  LayoutDashboard,
  Compass,
  SlidersHorizontal,
  GitCompareArrows,
  ChartNoAxesCombined,
  FlaskConical,
  ShieldCheck,
  Tags,
  Radio,
  Fingerprint,
  Settings,
  type LucideIcon,
} from 'lucide-react';
export const navigation = [
  {
    group: 'Plan',
    items: [
      {
        slug: 'command-center',
        title: 'Command Center',
        icon: LayoutDashboard,
      },
      { slug: 'opportunities', title: 'Opportunities', icon: Compass },
      { slug: 'optimizer', title: 'Optimizer Studio', icon: SlidersHorizontal },
      { slug: 'compare', title: 'Compare plans', icon: GitCompareArrows },
    ],
  },
  {
    group: 'Understand',
    items: [
      { slug: 'demand', title: 'Demand Explorer', icon: ChartNoAxesCombined },
      { slug: 'model-lab', title: 'Model Lab', icon: FlaskConical },
    ],
  },
  {
    group: 'Control',
    items: [
      { slug: 'risk', title: 'Risk Lab', icon: ShieldCheck },
      { slug: 'pricing', title: 'Pricing & Timing', icon: Tags },
      { slug: 'live-ops', title: 'Live Ops', icon: Radio },
    ],
  },
  {
    group: 'Prove',
    items: [{ slug: 'proof', title: 'Proof', icon: Fingerprint }],
  },
] as const;
export const settingsItem = {
  slug: 'settings',
  title: 'Settings',
  icon: Settings,
} as const;
export type NavItem = { slug: string; title: string; icon: LucideIcon };
export const allNavItems = [
  ...navigation.flatMap((group) => [...group.items]),
  settingsItem,
];
