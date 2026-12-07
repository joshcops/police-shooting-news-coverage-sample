# Kitchen-sink two-margin model on ALL (fatal + non-fatal) named, non-suicide
# victims, WITHIN media markets: same covariates as fig07 plus media-market and year
# fixed effects. Market-level covariates (media-market density, market size) are
# absorbed by the market FE and dropped. Extensive margin = FE logit (markets where
# every victim, or none, was covered drop out); intensive margin = FE Poisson.
# Same style as fig06b.

suppressPackageStartupMessages({library(fixest); library(ggplot2)})
OUT <- "figures"

d <- read.csv("data/final/gva_victim_coverage.csv", stringsAsFactors = FALSE)
d <- d[d$suicide == 0 & d$named == 1, ]          # both fatal & non-fatal

z <- function(x) (x - mean(x, na.rm=TRUE)) / sd(x, na.rm=TRUE)
d$log_loc_density <- log(d$loc_density + 1)
d$year <- substr(d$victim_date, 1, 4)

cont <- c("age_i","log_loc_density","loc_share_of_dma_pop","loc_pct_nh_black",
          "loc_pct_hispanic","comp_30","loc_pvi")
for (v in cont) d[[paste0("z_", v)]] <- z(d[[v]])

rhs <- paste(c("fatal","female", paste0("z_", cont)), collapse = " + ")
fe  <- "| search_market + year"
d <- d[complete.cases(d[, c("any","coverage","search_market","year","fatal","female",
                            paste0("z_", cont))]), ]
cat(sprintf("Sample n = %d (%.1f%% covered; %.0f%% fatal), %d markets\n",
            nrow(d), 100*mean(d$any), 100*mean(d$fatal), length(unique(d$search_market))))

# --- fit both margins -------------------------------------------------------
m_ext <- feglm(as.formula(paste("any ~", rhs, fe)), data = d, family = binomial(),
               cluster = ~search_market)
dc <- d[d$coverage > 0, ]
m_int <- fepois(as.formula(paste("coverage ~", rhs, fe)), data = dc,
                cluster = ~search_market)

tidy_fe <- function(m) {
  b <- coef(m); se <- se(m)                 # clustered by market (set in the fit)
  data.frame(term = names(b), est = b, lo = b-1.96*se, hi = b+1.96*se)
}
te <- tidy_fe(m_ext)
te$margin <- sprintf("Extensive margin  (n = %s victims, %d markets)\n(odds of a victim receiving any coverage)",
                     format(nobs(m_ext), big.mark=","), m_ext$fixef_sizes[["search_market"]])
ti <- tidy_fe(m_int)
ti$margin <- sprintf("Intensive margin  (n = %s covered victims, %d markets)\n(count of broadcast segments among covered victims)",
                     format(nobs(m_int), big.mark=","), m_int$fixef_sizes[["search_market"]])
tab <- rbind(te, ti)
# coefficient table (OR / IRR) for the numbers sheet, pipeline/06_numbers_sheet.py
dir.create(file.path(OUT, "estimates"), showWarnings = FALSE)
write.csv(data.frame(margin = rep(c("extensive", "intensive"), c(nrow(te), nrow(ti))),
                     n = rep(c(nobs(m_ext), nobs(m_int)), c(nrow(te), nrow(ti))),
                     term = tab$term, est = exp(tab$est), lo = exp(tab$lo), hi = exp(tab$hi)),
          file.path(OUT, "estimates", "fig7b_kitchensink_all_fe.csv"), row.names = FALSE)
tab[, c("est","lo","hi")] <- exp(tab[, c("est","lo","hi")])

# --- pretty labels + grouping ----------------------------------------------
lab <- c(
 z_age_i="Victim age", female="Female victim", fatal="Fatal shooting (ref non-fatal)",
 z_log_loc_density="County density (log)", z_loc_share_of_dma_pop="County share of media market population",
 z_loc_pct_nh_black="County % Black", z_loc_pct_hispanic="County % Hispanic",
 z_comp_30="Recent competition (30d)", z_loc_pvi="County Dem lean (PVI)")
grp <- c(rep("Victim",2), "Fatality", rep("County",4), "Media market", "Political")
names(grp) <- names(lab)
order_terms <- names(lab)
tab <- tab[tab$term %in% order_terms, ]
tab$label <- factor(lab[tab$term], levels = rev(unname(lab[order_terms])))
tab$grp   <- factor(grp[tab$term],
                    levels = c("Victim","Fatality","County","Media market","Political"))

# --- plot (identical style to fig07) ----------------------------------------
theme_ac <- theme_classic(base_family="Times", base_size=10) +
  theme(axis.line=element_line(linewidth=.3), panel.grid=element_blank(),
        strip.background.x=element_blank(),
        strip.background.y=element_rect(fill="grey85", colour="grey60", linewidth=.3),
        strip.text.x=element_text(face="plain", size=10),
        legend.position="none",
        strip.text.y.left=element_text(angle=0, hjust=1, size=8.2, face="bold"),
        panel.spacing.y=unit(9,"pt"),
        panel.border=element_rect(colour="grey80", fill=NA, linewidth=.3))

tab$sig <- tab$lo > 1 | tab$hi < 1        # 95% CI excludes 1 -> significant
glev <- levels(tab$grp); shade <- glev[seq(1, length(glev), 2)]
bg <- expand.grid(grp=factor(shade, levels=glev), margin=unique(tab$margin))

# Log axis with constant multiplicative (x1.25) steps -> tick marks are evenly
# spaced on the page AND symmetric about 1 (reciprocal pairs), unlike round-number
# breaks on a log scale. Minor ticks sit at the geometric midpoints.
mk <- 1.25^(-3:3)                       # 0.51 0.64 0.80 1.00 1.25 1.56 1.95
mn <- 1.25^(seq(-2.5, 2.5, by = 1))     # halfway minor ticks
p <- ggplot(tab, aes(est, label, colour=sig)) +
  geom_rect(data=bg, inherit.aes=FALSE,
            aes(xmin=0, xmax=Inf, ymin=-Inf, ymax=Inf), fill="grey94") +   # 0, not -Inf: log10(-Inf) is NaN and drops the rect
  geom_vline(xintercept=1, linetype=2, colour="grey55", linewidth=.4) +
  geom_errorbarh(aes(xmin=lo, xmax=hi), height=0, linewidth=.5) +
  geom_point(aes(fill=sig), size=1.9, shape=21) +
  scale_colour_manual(values=c(`FALSE`="grey50", `TRUE`="#08519c")) +
  scale_fill_manual(values=c(`FALSE`="grey50", `TRUE`="#08519c")) +
  facet_grid(grp ~ margin, scales="free", space="free_y", switch="y") +
  scale_x_log10(
    breaks = mk, labels = sprintf("%.2f", mk),
    minor_breaks = mn,
    guide = guide_axis(minor.ticks = TRUE)) +
  labs(x=NULL,   # axis explanation lives in the LaTeX caption
      
       y=NULL) +
  theme_ac +
  theme(axis.ticks.y=element_blank(),
        plot.title.position="plot", plot.title=element_text(hjust=0.5),   # long title: center on the full width
        axis.minor.ticks.x.bottom=element_line(linewidth=.25, colour="grey45"),
        axis.ticks.length.x=unit(3.5,"pt"))

ggsave(file.path(OUT,"fig7b_kitchensink_all_fe.pdf"), p, width=9.6, height=5.4,
       device=pdf, family="Times")
cat("wrote fig7b_kitchensink_all_fe.pdf\n")
