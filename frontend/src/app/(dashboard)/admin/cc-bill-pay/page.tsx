import { redirect } from "next/navigation";

export default function AdminCcBillPayRedirectPage() {
  redirect("/admin/cc-bill-pay/transactions");
}
