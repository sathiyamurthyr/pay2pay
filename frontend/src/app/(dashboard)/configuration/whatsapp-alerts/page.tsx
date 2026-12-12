import { redirect } from "next/navigation";

export default function WhatsappAlertsRedirectPage() {
  redirect("/configuration/whatsapp-alerts/admin");
}
