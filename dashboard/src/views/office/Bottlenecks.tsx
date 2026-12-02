import { ageText } from "./decisions";
import type { Bottleneck } from "./timing";

/** The whiteboard's list of what holds the office up, longest first; a row flies the view to that agent. */
export function Bottlenecks({ items, now, find }: { items: Bottleneck[]; now: number; find: (id: string) => void }) {
  return (
    <section className="office-bottlenecks" aria-label="Bottlenecks">
      <h3>Bottlenecks</h3>
      {items.length ? (
        <ol>
          {items.map((item) => (
            <li key={item.id}>
              <button type="button" onClick={() => find(item.id)} title="Show this agent on the floor">
                <span className="office-bottleneck-time">{ageText(now - item.seconds, now)}</span>
                <span className="office-bottleneck-name">{item.name}</span>
                <span className="office-bottleneck-reason">{item.reason}</span>
              </button>
            </li>
          ))}
        </ol>
      ) : (
        <p>Nothing is held up.</p>
      )}
    </section>
  );
}
