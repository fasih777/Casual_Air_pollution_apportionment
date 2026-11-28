import type { MoodKey } from "@/lib/aqi";
import styles from "./AirBuddy.module.css";

const SKIN = "#f3c49e";
const SKIN_SHADE = "#e3a97f";
const HAIR = "#2a1d17";
const INK = "#2a1d17";

const SHIRT: Record<MoodKey, string> = {
  good: "#1f9d55",
  moderate: "#e2a800",
  sensitive: "#ea6a12",
  unhealthy: "#d64545",
  hazardous: "#7b3fa0",
};

/** An original cartoon boy whose face and mask follow the air quality. */
export default function AirBuddy({ mood, label }: { mood: MoodKey; label: string }) {
  return (
    <svg viewBox="0 0 240 270" className={styles.buddy} data-mood={mood} role="img" aria-label={label}>
      {/* smog behind him when the air is bad */}
      {(mood === "sensitive" || mood === "unhealthy" || mood === "hazardous") && (
        <g className={styles.smog} fill={mood === "hazardous" ? "#9b6ab8" : "#b9a39d"}>
          <circle cx="36" cy="70" r="26" />
          <circle cx="208" cy="58" r="22" />
          <circle cx="214" cy="150" r="18" />
          <circle cx="22" cy="160" r="16" />
        </g>
      )}

      {/* shirt and neck */}
      <path d="M28 270 C28 214 68 194 120 194 C172 194 212 214 212 270 Z" fill={SHIRT[mood]} />
      <path d="M96 196 Q120 214 144 196" fill="none" stroke="rgba(0,0,0,.25)" strokeWidth="4" strokeLinecap="round" />
      <rect x="104" y="170" width="32" height="30" rx="8" fill={SKIN_SHADE} />

      {/* ears and head */}
      <circle cx="52" cy="120" r="15" fill={SKIN} />
      <circle cx="52" cy="120" r="7" fill={SKIN_SHADE} />
      <circle cx="188" cy="120" r="15" fill={SKIN} />
      <circle cx="188" cy="120" r="7" fill={SKIN_SHADE} />
      <ellipse cx="120" cy="114" rx="68" ry="72" fill={SKIN} />

      {/* hair */}
      <path
        d="M52 104 C46 58 80 34 122 34 C164 34 196 60 188 104 C180 86 164 74 142 72 C152 82 154 92 150 98 C136 82 110 72 86 78 C94 84 96 90 94 96 C80 90 64 92 52 104 Z"
        fill={HAIR}
      />

      {mood === "good" && <Happy />}
      {mood === "moderate" && <Unhappy />}
      {(mood === "sensitive" || mood === "unhealthy") && <Masked />}
      {mood === "hazardous" && <GasMasked />}
    </svg>
  );
}

function Happy() {
  return (
    <g>
      {/* raised brows and smiling closed eyes */}
      <path d="M82 96 Q95 88 108 94" fill="none" stroke={INK} strokeWidth="5" strokeLinecap="round" />
      <path d="M132 94 Q145 88 158 96" fill="none" stroke={INK} strokeWidth="5" strokeLinecap="round" />
      <path d="M83 122 Q95 108 107 122" fill="none" stroke={INK} strokeWidth="5.5" strokeLinecap="round" />
      <path d="M133 122 Q145 108 157 122" fill="none" stroke={INK} strokeWidth="5.5" strokeLinecap="round" />
      <ellipse cx="76" cy="142" rx="11" ry="7" fill="#ff8f8f" opacity=".55" />
      <ellipse cx="164" cy="142" rx="11" ry="7" fill="#ff8f8f" opacity=".55" />
      {/* big open smile */}
      <path d="M92 146 Q120 182 148 146 Z" fill="#7a2630" />
      <path d="M104 162 Q120 176 136 162 Q120 156 104 162 Z" fill="#ff7a8a" />
      <path d="M92 146 L148 146" stroke="#7a2630" strokeWidth="3" strokeLinecap="round" />
      {/* sparkles */}
      <g fill="#ffd43b">
        <path d="M200 40 l4 10 10 4 -10 4 -4 10 -4 -10 -10 -4 10 -4z" />
        <path d="M30 60 l3 7 7 3 -7 3 -3 7 -3 -7 -7 -3 7 -3z" />
      </g>
    </g>
  );
}

function OpenEyes({ worried = true, lids = false }: { worried?: boolean; lids?: boolean }) {
  return (
    <g>
      {worried ? (
        <>
          <path d="M82 104 L106 96" stroke={INK} strokeWidth="5" strokeLinecap="round" />
          <path d="M134 96 L158 104" stroke={INK} strokeWidth="5" strokeLinecap="round" />
        </>
      ) : null}
      <ellipse cx="95" cy="120" rx="11" ry="12" fill="#fff" />
      <ellipse cx="145" cy="120" rx="11" ry="12" fill="#fff" />
      <circle cx="96" cy="124" r="6.5" fill={INK} />
      <circle cx="146" cy="124" r="6.5" fill={INK} />
      <circle cx="98" cy="122" r="2" fill="#fff" />
      <circle cx="148" cy="122" r="2" fill="#fff" />
      {lids && (
        <>
          <path d="M83 116 Q95 104 107 116 L107 108 L83 108 Z" fill={SKIN} />
          <path d="M133 116 Q145 104 157 116 L157 108 L133 108 Z" fill={SKIN} />
          <path d="M84 116 Q95 110 106 116" stroke={INK} strokeWidth="2.5" fill="none" />
          <path d="M134 116 Q145 110 156 116" stroke={INK} strokeWidth="2.5" fill="none" />
        </>
      )}
    </g>
  );
}

function Unhappy() {
  return (
    <g>
      <OpenEyes />
      {/* frown and a sweat drop */}
      <path d="M100 164 Q120 148 140 164" fill="none" stroke="#7a2630" strokeWidth="5" strokeLinecap="round" />
      <path d="M176 84 q8 12 0 18 q-8 -6 0 -18z" fill="#7cc6ff" />
    </g>
  );
}

function Masked() {
  return (
    <g>
      <OpenEyes lids />
      {/* surgical mask with straps */}
      <path d="M70 136 L54 120" stroke="#cfe3f3" strokeWidth="4" />
      <path d="M170 136 L186 120" stroke="#cfe3f3" strokeWidth="4" />
      <path d="M70 132 Q120 120 170 132 L165 170 Q120 192 75 170 Z" fill="#e6f4ff" stroke="#9cc4e4" strokeWidth="2.5" />
      <path d="M78 145 Q120 136 162 145" fill="none" stroke="#b6d6ef" strokeWidth="2.5" />
      <path d="M78 157 Q120 149 162 157" fill="none" stroke="#b6d6ef" strokeWidth="2.5" />
      {/* cough puffs */}
      <g fill="#b9a39d" opacity=".7">
        <circle cx="184" cy="168" r="5" />
        <circle cx="196" cy="160" r="3.5" />
        <circle cx="204" cy="150" r="2.5" />
      </g>
    </g>
  );
}

function GasMasked() {
  return (
    <g>
      {/* head strap */}
      <path d="M54 112 Q120 92 186 112" fill="none" stroke="#2e3238" strokeWidth="8" />
      {/* goggles */}
      <circle cx="95" cy="118" r="19" fill="#2e3238" />
      <circle cx="145" cy="118" r="19" fill="#2e3238" />
      <circle cx="95" cy="118" r="13" fill="#a8dcef" />
      <circle cx="145" cy="118" r="13" fill="#a8dcef" />
      <circle cx="96" cy="121" r="5" fill={INK} />
      <circle cx="146" cy="121" r="5" fill={INK} />
      <path d="M88 110 q4 -4 9 -3" stroke="#fff" strokeWidth="3" strokeLinecap="round" fill="none" />
      <path d="M138 110 q4 -4 9 -3" stroke="#fff" strokeWidth="3" strokeLinecap="round" fill="none" />
      {/* respirator snout and filter */}
      <path d="M82 140 Q120 128 158 140 L152 176 Q120 194 88 176 Z" fill="#4a515c" />
      <path d="M90 146 Q120 138 150 146" fill="none" stroke="#666e7a" strokeWidth="3" />
      <circle cx="120" cy="182" r="18" fill="#6b737e" stroke="#2e3238" strokeWidth="4" />
      <path d="M110 176 H130 M108 182 H132 M110 188 H130" stroke="#2e3238" strokeWidth="2.5" strokeLinecap="round" />
      <circle cx="80" cy="166" r="9" fill="#5b636e" stroke="#2e3238" strokeWidth="3" />
      <circle cx="160" cy="166" r="9" fill="#5b636e" stroke="#2e3238" strokeWidth="3" />
    </g>
  );
}
