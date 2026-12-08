import { Platform, StyleSheet } from "react-native";

export const colors = {
  background: "#f5f6f8",
  card: "#ffffff",
  text: "#1f2328",
  muted: "#8b949e",
  primary: "#1f6feb",
  buy: "#cf222e",
  sell: "#1a7f37",
  gold: "#bf8700",
  border: "#e5e7eb",
};

export const styles = StyleSheet.create({
  // the phone's status bar; a web page starts below it
  screen: { flex: 1, backgroundColor: colors.background, paddingTop: Platform.OS === "web" ? 12 : 48 },
  header: { flexDirection: "row", alignItems: "center", paddingHorizontal: 16, paddingBottom: 12 },
  title: { fontSize: 20, fontWeight: "600", color: colors.text, flex: 1 },
  link: { color: colors.primary, fontSize: 15, paddingHorizontal: 4 },
  card: { backgroundColor: colors.card, marginHorizontal: 12, marginVertical: 6, padding: 14, borderRadius: 10 },
  row: { flexDirection: "row", alignItems: "center" },
  label: { color: colors.muted, fontSize: 13, width: 72 },
  value: { color: colors.text, fontSize: 15, flex: 1 },
  input: {
    backgroundColor: colors.card, borderColor: colors.border, borderWidth: 1, borderRadius: 8,
    paddingHorizontal: 12, paddingVertical: 10, fontSize: 16, marginBottom: 12,
  },
  button: { backgroundColor: colors.primary, borderRadius: 8, paddingVertical: 12, alignItems: "center" },
  buttonText: { color: "#fff", fontSize: 16, fontWeight: "600" },
  buttonOutline: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.primary },
  buttonOutlineText: { color: colors.primary, fontSize: 16, fontWeight: "600" },
  error: { color: colors.buy, marginBottom: 12 },
  muted: { color: colors.muted, fontSize: 13 },
  disclaimer: { color: colors.muted, fontSize: 12, textAlign: "center", padding: 16 },
  tab: { flex: 1, paddingVertical: 8, alignItems: "center", borderBottomWidth: 2, borderBottomColor: "transparent" },
  tabActive: { borderBottomColor: colors.primary },
  tabText: { fontSize: 15, color: colors.muted },
  tabTextActive: { color: colors.primary, fontWeight: "600" },
});

export function actionColor(action: string): string {
  if (action === "watch") {
    return colors.primary;
  }
  return action === "follow" || action === "add" ? colors.buy : colors.sell;
}

// A-share convention: red for gains, green for losses.
export function changeColor(changePct: number): string {
  return changePct >= 0 ? colors.buy : colors.sell;
}
