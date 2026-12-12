import { redirect } from "next/navigation";

export default function AdminApprovalsRedirectPage() {
  redirect("/approvals/retailers");
}
