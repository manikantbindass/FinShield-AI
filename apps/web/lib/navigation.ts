import {
  Activity, Bell, BookOpen, Boxes, ClipboardCheck, FileBarChart, Fingerprint,
  GitFork, LayoutDashboard, ListChecks, ScanSearch, ShieldCheck, Users,
} from "lucide-react";

export const navigation = [
  { label: "Overview", items: [
    { slug: "", title: "Dashboard", icon: LayoutDashboard, permission: "dashboard:read" },
    { slug: "alerts", title: "Alerts", icon: Bell, permission: "alerts:read" },
  ] },
  { label: "Intelligence", items: [
    { slug: "fraud", title: "Fraud Intelligence", icon: Fingerprint, permission: "fraud:read" },
    { slug: "networks", title: "Risk Networks", icon: GitFork, permission: "graph:read" },
    { slug: "investigations", title: "Investigations", icon: ScanSearch, permission: "investigation:read" },
    { slug: "regulatory", title: "Regulatory Intelligence", icon: BookOpen, permission: "regulatory:read" },
    { slug: "compliance", title: "Compliance", icon: ClipboardCheck, permission: "compliance:read" },
    { slug: "cyber", title: "Cyber Risk", icon: ShieldCheck, permission: "cyber:read" },
  ] },
  { label: "Governance", items: [
    { slug: "governance", title: "AI Governance", icon: ListChecks, permission: "model:read" },
    { slug: "models", title: "Models", icon: Boxes, permission: "model:read" },
    { slug: "audit", title: "Audit Logs", icon: Activity, permission: "audit:read" },
    { slug: "reports", title: "Reports", icon: FileBarChart, permission: "reports:read" },
    { slug: "administration", title: "Administration", icon: Users, permission: "users:manage" },
  ] },
];
