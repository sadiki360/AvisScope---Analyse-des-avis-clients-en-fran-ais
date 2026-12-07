if (typeof Chart !== "undefined") {
  document.querySelectorAll("canvas[data-chart]").forEach((canvas) => {
    const points = JSON.parse(canvas.dataset.points);
    const kind = canvas.dataset.chart;
    const grouped = points[0].length === 3;
    const isTimeline = kind === "timeline" || kind === "sentiment-timeline";
    const bar = grouped || isTimeline || kind === "themes";
    const datasets = grouped ? [
      { label: "Positifs", data: points.map(([, positive]) => positive), backgroundColor: "#188267" },
      { label: "Négatifs", data: points.map(([, , negative]) => negative), backgroundColor: "#a9344d" },
    ] : [{
      label: "Avis",
      data: points.map(([, count]) => count),
      backgroundColor: kind === "sentiment" ? ["#188267", "#a9344d"] :
        bar ? "#188267" : ["#188267", "#a5d8bb", "#5cb996", "#416c5e"],
    }];
    canvas.parentElement.hidden = false;
    new Chart(canvas, {
      type: bar ? "bar" : "doughnut",
      data: { labels: points.map(([label]) => label), datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        scales: bar ? {
          x: { stacked: grouped },
          y: { stacked: grouped, beginAtZero: true, ticks: { precision: 0 } },
        } : {},
        plugins: { legend: { display: grouped || !bar, position: "bottom" } },
      },
    });
    canvas.closest(".chart-panel").querySelector(".chart-data").open = false;
  });
}
