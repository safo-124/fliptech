/** What a seller receives and what buyers see, for a price as typed, where
 * buyers pay `percent` buyer protection on top (backend marketplace/fees.py). */
export function feeSplit(price: string, percent: number) {
  const amount = Number(String(price).replace(/,/g, ""));
  if (!price.trim() || !Number.isFinite(amount) || amount <= 0) return null;
  const fee = Math.round(amount * percent) / 100;
  return { yours: amount.toFixed(2), fee: fee.toFixed(2), shown: (amount + fee).toFixed(2) };
}
