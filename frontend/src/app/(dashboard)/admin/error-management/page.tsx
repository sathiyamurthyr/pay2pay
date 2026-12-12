import { redirect } from "next/navigation";

export default function AdminErrorManagementRedirectPage() {
  redirect("/admin/error-management/api-logs");
}
