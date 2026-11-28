import styles from "./BlockedCv.module.css";

/** One fold of blocked temporal cross-fitting: 30-day blocks, 48-hour embargo. */
export default function BlockedCv() {
  const blocks = 12;
  const evalBlock = 5;
  const W = 640;
  const bw = W / blocks;
  const gap = bw * 0.065; // 48 h of a 30-day block
  return (
    <figure className={styles.fig}>
      <svg viewBox={`0 0 ${W} 74`} className={styles.svg} role="img" aria-label="Twelve 30-day blocks across a year. One block is held out for evaluation; 48 hours on each side are dropped as an embargo; the rest train the weather models.">
        {Array.from({ length: blocks }, (_, i) => {
          const isEval = i === evalBlock;
          return <rect key={i} x={i * bw + 1} y={14} width={bw - 2} height={30} rx={3} className={isEval ? styles.eval : styles.train} />;
        })}
        <rect x={evalBlock * bw - gap} y={10} width={gap + 1} height={38} className={styles.embargo} />
        <rect x={(evalBlock + 1) * bw - 1} y={10} width={gap + 1} height={38} className={styles.embargo} />
        <text x={(evalBlock + 0.5) * bw} y={66} textAnchor="middle" className={styles.txt}>held out</text>
        <text x={bw * 1.5} y={66} textAnchor="middle" className={styles.txt}>train</text>
        <text x={bw * 9} y={66} textAnchor="middle" className={styles.txt}>train</text>
        <text x={0} y={8} className={styles.axis}>Jan</text>
        <text x={W} y={8} textAnchor="end" className={styles.axis}>Dec</text>
      </svg>
      <figcaption className={styles.cap}>
        <span><i className={styles.kTrain} /> fits the weather models</span>
        <span><i className={styles.kEval} /> predicted out of time</span>
        <span><i className={styles.kEmb} /> 48-hour embargo, dropped so pollution carried over between days cannot leak</span>
      </figcaption>
    </figure>
  );
}
