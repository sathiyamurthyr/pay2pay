import { redirect } from "next/navigation";

export default function AdminQrPayinRedirectPage() {
  redirect("/admin/qr-payin/transactions");
}
