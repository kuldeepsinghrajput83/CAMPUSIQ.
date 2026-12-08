import AppLayout from "./AppLayout";

const NAV = [
  { to: "/student", label: "Dashboard" },
  { to: "/student/growth", label: "Growth profile" },
  { to: "/student/placements", label: "Placement portal" },
];

export default function StudentLayout() {
  return <AppLayout roleLabel="Student" nav={NAV} />;
}
