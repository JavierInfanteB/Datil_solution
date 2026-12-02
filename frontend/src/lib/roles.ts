import {
  Activity,
  Database,
  FileSearch,
  LayoutDashboard,
  Settings,
  ShieldCheck,
  Users,
  type LucideIcon,
} from "lucide-react";
import type { UserRole } from "../store/auth";

export interface RoleMeta {
  label: string;
  description: string;
  /** Landing route after login. */
  home: string;
  /** Tailwind classes for the badge. */
  badge: string;
}

export const ROLE_META: Record<UserRole, RoleMeta> = {
  CLIENT: {
    label: "Cliente Inversionista",
    description: "Portafolio consolidado, desempeño y movimientos",
    home: "/client",
    badge: "bg-blue-100 text-blue-800",
  },
  ADVISOR: {
    label: "Asesor Financiero",
    description: "Clientes asignados, idoneidad y alertas",
    home: "/advisor",
    badge: "bg-emerald-100 text-emerald-800",
  },
  OPERATIONS: {
    label: "Operaciones / Back Office",
    description: "Ingesta, valuación y conciliación",
    home: "/operations",
    badge: "bg-amber-100 text-amber-800",
  },
  RISK_COMPLIANCE: {
    label: "Riesgos y Cumplimiento",
    description: "Límites de concentración y alertas",
    home: "/risk",
    badge: "bg-rose-100 text-rose-800",
  },
  PORTFOLIO_MANAGER: {
    label: "Administración de Inversiones",
    description: "Analítica multi-portafolio y benchmark",
    home: "/portfolio-manager",
    badge: "bg-violet-100 text-violet-800",
  },
  AUDITOR: {
    label: "Auditoría / Control Interno",
    description: "Bitácora inmutable y exportes",
    home: "/audit",
    badge: "bg-slate-200 text-slate-800",
  },
  SYSTEM_ADMIN: {
    label: "Administrador del Sistema",
    description: "Catálogos, divisas, instrumentos y usuarios",
    home: "/admin",
    badge: "bg-cyan-100 text-cyan-800",
  },
};

export const ALL_ROLES = Object.keys(ROLE_META) as UserRole[];

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Roles allowed to open the route. Mirrors the backend guards; the API still enforces them. */
  roles: UserRole[];
}

export const NAV_ITEMS: NavItem[] = [
  { to: "/client", label: "Mi portafolio", icon: LayoutDashboard, roles: ["CLIENT"] },
  { to: "/advisor", label: "Mis clientes", icon: Users, roles: ["ADVISOR"] },
  { to: "/operations", label: "Operaciones", icon: Database, roles: ["OPERATIONS", "SYSTEM_ADMIN"] },
  { to: "/risk", label: "Riesgos y cumplimiento", icon: ShieldCheck, roles: ["RISK_COMPLIANCE", "SYSTEM_ADMIN"] },
  {
    to: "/portfolio-manager",
    label: "Administración de inversiones",
    icon: Activity,
    roles: ["PORTFOLIO_MANAGER", "SYSTEM_ADMIN"],
  },
  { to: "/audit", label: "Auditoría", icon: FileSearch, roles: ["AUDITOR", "SYSTEM_ADMIN"] },
  { to: "/admin", label: "Administración", icon: Settings, roles: ["SYSTEM_ADMIN"] },
];

export function navFor(role: UserRole): NavItem[] {
  return NAV_ITEMS.filter((item) => item.roles.includes(role));
}

export function canAccess(role: UserRole, path: string): boolean {
  return NAV_ITEMS.some((item) => path.startsWith(item.to) && item.roles.includes(role));
}

export function homeFor(role: UserRole): string {
  return ROLE_META[role].home;
}

/** Quick-switch accounts created by the seed script (`app/db/seed.py`). No passwords live here. */
export const DEMO_ACCOUNTS: { role: UserRole; email: string }[] = [
  { role: "CLIENT", email: "cliente.demo@datil.example" },
  { role: "ADVISOR", email: "asesor.demo@datil.example" },
  { role: "OPERATIONS", email: "operaciones.demo@datil.example" },
  { role: "RISK_COMPLIANCE", email: "riesgos.demo@datil.example" },
  { role: "PORTFOLIO_MANAGER", email: "inversiones.demo@datil.example" },
  { role: "AUDITOR", email: "auditor.demo@datil.example" },
  { role: "SYSTEM_ADMIN", email: "admin.demo@datil.example" },
];
