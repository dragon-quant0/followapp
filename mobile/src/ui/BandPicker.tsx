import { Pressable, Text, View } from "react-native";

import type { BandOption } from "../core/types";
import { colors, styles } from "./styles";

interface Props {
  bands: BandOption[];
  // the band chosen; "" none yet
  value: string;
  onChange(band: string): void;
  disabled?: boolean;
}

// The capital bands (资金规模) as buttons, one chosen.
export function BandPicker({ bands, value, onChange, disabled }: Props) {
  return (
    <View style={[styles.row, { flexWrap: "wrap", gap: 8, marginBottom: 12 }]}>
      {bands.map((band) => {
        const chosen = band.key === value;
        return (
          <Pressable
            key={band.key}
            testID={`band-${band.key}`}
            disabled={disabled}
            onPress={() => onChange(band.key)}
            style={{
              borderWidth: 1, borderRadius: 16, paddingVertical: 6, paddingHorizontal: 12,
              borderColor: chosen ? colors.primary : colors.muted,
              backgroundColor: chosen ? colors.primary : colors.card,
              opacity: disabled ? 0.6 : 1,
            }}
          >
            <Text style={{ color: chosen ? "#fff" : colors.text, fontSize: 14 }}>{band.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}
