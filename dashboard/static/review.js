/* Shared utilities for the review dashboard. */

/**
 * Periodically refresh the review queue stats displayed in the nav bar.
 * Runs every 30s when the queue page is active.
 */
(function () {
    if (!document.getElementById('queue-table')) return;

    setInterval(async () => {
        try {
            const res = await fetch('/api/review/queue?limit=1');
            const data = await res.json();
            const stats = data.stats;
            const el = document.getElementById('stat-pending');
            if (el) el.textContent = stats.pending;
            const overdue = document.getElementById('stat-overdue');
            if (overdue) overdue.textContent = stats.overdue;
        } catch { /* silent */ }
    }, 30_000);
})();
