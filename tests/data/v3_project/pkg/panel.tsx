export function Panel({ title }: { title: string }) {
  return (
    <section className="panel">
      {/* heading */}
      <h1>{title}</h1>
      <p>shown first</p>
    </section>
  );
}
