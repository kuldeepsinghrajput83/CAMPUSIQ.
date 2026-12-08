import AppLayout from "./AppLayout";

const NAV = [
  { to: "/faculty", label: "Dashboard" },
  { to: "/faculty/placements", label: "Placements" },
  { to: "/faculty/analytics", label: "Analytics" },
];

export default function FacultyLayout() {
  return <AppLayout roleLabel="Faculty" nav={NAV} />;
}
