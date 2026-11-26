export default function Heatmap({ files }) {
  if (!files || files.length === 0) return null
  const max = Math.max(...files.map((f) => f.score), 1)

  return (
    <section className="card" style={{ marginTop: 16 }}>
      <div className="card__title">问题最集中的文件</div>
      <div className="heat">
        {files.map((item) => (
          <div key={item.path} className="heat__row">
            <span className="heat__path" title={item.path}>
              {item.path}
            </span>
            <span className="heat__track">
              <span className="heat__fill" style={{ width: `${(item.score / max) * 100}%` }} />
            </span>
          </div>
        ))}
      </div>
    </section>
  )
}