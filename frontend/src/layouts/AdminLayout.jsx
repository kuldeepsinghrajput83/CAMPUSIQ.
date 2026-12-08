import AppLayout from "./AppLayout";

const NAV = [
  { to: "/admin", label: "Dashboard" },
  { to: "/admin/placements", label: "Placements" },
  { to: "/admin/analytics", label: "Analytics" },
];

export default function AdminLayout() {
  return <AppLayout roleLabel="Administrator" nav={NAV} />;
}
