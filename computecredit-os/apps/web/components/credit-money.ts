export const usd = (c: number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(
    c / 100,
  );
export function parseCents(value: string) {
  if (!/^\d+(\.\d{1,2})?$/.test(value))
    throw Error("Enter USD amounts with up to two decimal places.");
  const [whole, frac = ""] = value.split(".");
  const cents = Number(whole) * 100 + Number(frac.padEnd(2, "0"));
  if (!Number.isSafeInteger(cents))
    throw Error("Amount exceeds supported precision.");
  return cents;
}

export function readCents(form: FormData, k: string) {
  return parseCents(String(form.get(k)));
}
