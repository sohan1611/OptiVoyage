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
  ClipboardList,
  CalendarDays,
  Wallet,
  Fingerprint,
  Settings,
  Building2,
  Database,
  UsersRound,
  type LucideIcon,
} from 'lucide-react';
export const navigation = [
  {
    group: 'Overview',
    items: [
      {
        slug: 'command-center',
        title: 'Command Center',
        icon: LayoutDashboard,
      },
    ],
  },
  {
    group: 'Discover',
    items: [
      { slug: 'opportunities', title: 'Opportunities', icon: Compass },
      { slug: 'demand', title: 'Demand Explorer', icon: ChartNoAxesCombined },
      { slug: 'suppliers', title: 'Suppliers', icon: Building2 },
    ],
  },
  {
    group: 'Plan',
    items: [
      { slug: 'optimizer', title: 'Optimizer Studio', icon: SlidersHorizontal },
      { slug: 'compare', title: 'Compare plans', icon: GitCompareArrows },
      { slug: 'pricing', title: 'Pricing & Timing', icon: Tags },
      { slug: 'risk', title: 'Risk Lab', icon: ShieldCheck },
    ],
  },
  {
    group: 'Execute',
    items: [
      { slug: 'live-ops', title: 'Live Ops', icon: Radio },
      { slug: 'orders', title: 'Procurement orders', icon: ClipboardList },
      { slug: 'calendar', title: 'Procurement calendar', icon: CalendarDays },
      { slug: 'financials', title: 'Plan financials', icon: Wallet },
    ],
  },
  {
    group: 'Evaluate',
    items: [
      { slug: 'proof', title: 'Proof', icon: Fingerprint },
      { slug: 'model-lab', title: 'Model Lab', icon: FlaskConical },
    ],
  },
  {
    group: 'Admin',
    items: [
      { slug: 'data-sources', title: 'Data sources', icon: Database },
      { slug: 'settings', title: 'Settings', icon: Settings },
      { slug: 'users', title: 'Users & access', icon: UsersRound },
    ],
  },
] as const;
export type NavItem = { slug: string; title: string; icon: LucideIcon };
export const allNavItems = navigation.flatMap(({ group, items }) =>
  [...items].map((item) => ({ ...item, group })),
);
