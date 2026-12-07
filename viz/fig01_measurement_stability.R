# =============================================================================
# fig01_measurement_stability.R
# Figure 1: measurement stability over time. PNAS 1.5 column (11.4 cm).
# Sample: named, non-suicide victims (the numbers-sheet analysis sample), fatal and
# non-fatal shown separately; quarters 2021Q1-2024Q4 (2025Q1 is partial, ends Jan 21).
#   A  victims per quarter, stacked fatal / non-fatal
#   B  % of victims with any coverage
#   C  mean segments per covered victim
# Bands: 95% CIs treating victims as independent (Wilson for B, normal for C).
# Grey band: 2023Q4, when the corpus provider moved to shorter, fixed-length segments.
# Writes the plotted values to figures/estimates/fig1_measurement_stability.csv.
# =============================================================================

suppressPackageStartupMessages({
  library(ggplot2); library(dplyr); library(tidyr)
})

OUT <- "figures"; dir.create(file.path(OUT, "estimates"), showWarnings = FALSE, recursive = TRUE)

FATAL_C <- "#08519c"; NONFATAL_C <- "#6baed6"      # same blues as figs 3, 13
INK <- "grey15"; MUTED <- "grey45"
COLS <- c(Fatal = FATAL_C, `Non-fatal` = NONFATAL_C)

# ---- Load and restrict sample ---------------------------------------------
d0 <- read.csv("data/final/gva_victim_coverage.csv", stringsAsFactors = FALSE)
d  <- d0[d0$named == 1 & d0$suicide == 0, ]
d$dt <- as.Date(d$victim_date)
d$q  <- as.Date(cut(d$dt, "quarter"))
d    <- d[d$q <= as.Date("2024-10-01"), ]          # 2024Q4 = last complete quarter
d$grp <- factor(ifelse(d$fatal == 1, "Fatal", "Non-fatal"), levels = c("Fatal", "Non-fatal"))
d$x  <- d$q + 45                                     # plot at mid-quarter

wilson <- function(k, n, z = 1.96) {
  p <- k / n; den <- 1 + z^2 / n
  c <- (p + z^2 / (2 * n)) / den; h <- z * sqrt(p * (1 - p) / n + z^2 / (4 * n^2)) / den
  cbind(c - h, c + h)
}

agg <- d %>%
  group_by(x, grp) %>%
  summarise(n = n(), k = sum(any),
            seg = mean(coverage[coverage > 0]),
            seg_se = sd(coverage[coverage > 0]) / sqrt(sum(coverage > 0)),
            .groups = "drop") %>%
  mutate(pct = 100 * k / n,
         pct_lo = 100 * wilson(k, n)[, 1], pct_hi = 100 * wilson(k, n)[, 2],
         seg_lo = seg - 1.96 * seg_se, seg_hi = seg + 1.96 * seg_se)

write.csv(transmute(agg, quarter = format(x - 45, "%Y-%m"), group = grp, victims = n,
                    covered = k, pct_covered = pct, pct_lo, pct_hi,
                    segs_per_covered = seg, seg_lo, seg_hi),
          file.path(OUT, "estimates", "fig1_measurement_stability.csv"), row.names = FALSE)

# ---- long format for one faceted plot ---------------------------------------
LV <- c("Victims\nper quarter", "Any coverage (%)", "Segments per\ncovered victim")
long <- bind_rows(
  transmute(agg, x, grp, metric = LV[1], y = n,   lo = NA_real_, hi = NA_real_),
  transmute(agg, x, grp, metric = LV[2], y = pct, lo = pct_lo, hi = pct_hi),
  transmute(agg, x, grp, metric = LV[3], y = seg, lo = seg_lo, hi = seg_hi)) %>%
  mutate(metric = factor(metric, levels = LV))
rates <- filter(long, metric != LV[1])

anchors <- data.frame(metric = factor(LV[2:3], levels = LV), x = min(d$x), y = c(0, 0), y2 = c(100, 20))
letters_df <- data.frame(metric = factor(LV, levels = LV), lab = c("A", "B", "C"))
shift <- data.frame(metric = factor(LV[2:3], levels = LV),
                    x0 = as.Date("2023-10-01"), x1 = as.Date("2024-01-01"))
shift_lab <- data.frame(metric = factor(LV[3], levels = LV), x = as.Date("2023-11-15"), y = 19.5,
                        lab = "Shorter corpus\nsegments")
last <- filter(rates, metric == LV[2], x == max(x))

f1 <- ggplot() +
  geom_rect(data = shift, aes(xmin = x0, xmax = x1, ymin = -Inf, ymax = Inf), fill = "grey92") +
  geom_text(data = shift_lab, aes(x, y, label = lab), size = 2.3, colour = MUTED,
            lineheight = 0.9, vjust = 1, family = "Times") +
  geom_col(data = filter(long, metric == LV[1]), aes(x, y, fill = grp),
           width = 72, colour = "white", linewidth = 0.25,
           position = position_stack(reverse = TRUE)) +
  geom_ribbon(data = rates, aes(x, ymin = lo, ymax = hi, fill = grp), alpha = 0.18) +
  geom_line(data = rates, aes(x, y, colour = grp), linewidth = 0.55) +
  geom_point(data = rates, aes(x, y, fill = grp), shape = 21, colour = "white",
             size = 1.7, stroke = 0.35) +
  geom_text(data = last, aes(x + 40, y, label = grp, colour = grp), hjust = 0, size = 2.5,
            family = "Times", vjust = ifelse(last$grp == "Fatal", -0.2, 1.2)) +
  geom_blank(data = anchors, aes(x, y)) + geom_blank(data = anchors, aes(x, y2)) +
  geom_text(data = letters_df, aes(x = -Inf, y = Inf, label = lab), hjust = -0.6, vjust = 1.2,
            fontface = "bold", size = 3.4, family = "Times") +
  facet_grid(metric ~ ., scales = "free_y", switch = "y") +
  scale_fill_manual(values = COLS, name = NULL) +
  scale_colour_manual(values = COLS, guide = "none") +
  scale_x_date(date_breaks = "1 year", date_labels = "%Y",
               expand = expansion(c(0.02, 0.13))) +
  scale_y_continuous(expand = expansion(c(0.04, 0.1))) +
  labs(x = NULL, y = NULL) +
  theme_classic(base_family = "Times", base_size = 8) +
  theme(axis.line = element_line(linewidth = 0.3, colour = MUTED),
        axis.ticks = element_line(linewidth = 0.3, colour = MUTED),
        axis.text = element_text(colour = INK),
        strip.background = element_blank(), strip.placement = "outside",
        strip.text.y.left = element_text(angle = 90, size = 8, lineheight = 0.9, colour = INK),
        legend.position = "top", legend.justification = "left",
        legend.key.size = unit(7, "pt"), legend.text = element_text(size = 7.5),
        legend.margin = margin(0, 0, -4, 0),
        panel.spacing.y = unit(8, "pt"),
        plot.margin = margin(4, 6, 4, 4))
ggsave(file.path(OUT, "fig1_measurement_stability.pdf"), f1, width = 4.49, height = 4.6,
       device = pdf, family = "Times")
cat("wrote fig1_measurement_stability.pdf\n")

# console summary (range, mean and SD across quarters)
for (g in levels(agg$grp)) {
  a <- agg[agg$grp == g, ]
  cat(sprintf("%-9s n=%d | any coverage %.1f-%.1f, mean %.1f (SD %.1f) | segments/covered %.1f-%.1f, mean %.1f (SD %.1f)\n",
              g, sum(a$n), min(a$pct), max(a$pct), mean(a$pct), sd(a$pct),
              min(a$seg), max(a$seg), mean(a$seg), sd(a$seg)))
}
