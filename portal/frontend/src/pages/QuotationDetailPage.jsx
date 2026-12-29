import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import PictureAsPdfIcon from "@mui/icons-material/PictureAsPdf";
import AttachFileIcon from "@mui/icons-material/AttachFile";
import GavelIcon from "@mui/icons-material/Gavel";
import api, { errorText } from "../api";
import { useAuth } from "../auth/AuthContext";
import { can } from "../auth/permissions";
import PageHeader from "../components/PageHeader";
import DetailActions from "../components/DetailActions";
import { SectionCard, StatTile } from "../components/Section";
import CancelOrders from "../components/CancelOrders";
import { AnalysisStatus } from "./QuotationAnalysisPage";
import { d, dt, inr, num } from "../utils/format";

const SPEC = {
  match: ["Matches", "success"],
  partial: ["Partly matches", "warning"],
  mismatch: ["Does not match", "error"],
  not_stated: ["Not stated", "warning"],
  not_checked: ["Could not be checked", "warning"],
};
const LABELS = {
  specification: "Specification",
  warranty: "Warranty",
  payment_terms: "Payment terms",
};
const text = (v) => v || "Not stated";

function Lines({ items }) {
  if (!items?.length) return "None";
  return (
    <Stack spacing={0.5}>
      {items.map((x) => (
        <Typography key={x} variant="body2" sx={{ color: "warning.main" }}>
          {x}
        </Typography>
      ))}
    </Stack>
  );
}

function SpecCheck({ q }) {
  const found = SPEC[q.spec_status];
  if (!found) return "No specification asked";
  return (
    <Stack spacing={0.5} sx={{ alignItems: "flex-start" }}>
      <Chip size="small" label={found[0]} color={found[1]} variant="outlined" />
      {q.spec_note && <Typography variant="body2">{q.spec_note}</Typography>}
    </Stack>
  );
}

const ROWS = [
  ["Unit price (without GST)", (q) => inr(q.unit_price)],
  ["Total incl. GST", (q) => <b>{inr(q.total_incl_gst)}</b>],
  [
    "Arrives",
    (q) => (
      <>
        {d(q.expected_date)}
        {!q.meets_deadline && (
          <Chip size="small" color="error" label="Late" sx={{ ml: 1 }} />
        )}
      </>
    ),
  ],
  [
    "Stock",
    (q) =>
      q.available ? (
        "In stock"
      ) : (
        <Chip size="small" color="error" label="Out of stock" />
      ),
  ],
  ["Specification offered", (q) => text(q.specification)],
  ["Specification check", (q) => <SpecCheck q={q} />],
  ["Warranty", (q) => text(q.warranty)],
  ["Payment terms", (q) => text(q.payment_terms)],
  ["Freight", (q) => text(q.freight)],
  ["Valid for", (q) => (q.validity_days ? `${q.validity_days} days` : text())],
  [
    "Read by",
    (q) =>
      q.entered_by ? (
        <Stack spacing={0.5} sx={{ alignItems: "flex-start" }}>
          <Chip
            size="small"
            color="warning"
            variant="outlined"
            label="Entered by hand"
          />
          <Typography variant="body2">
            {q.entered_by} · {q.entry_source}
          </Typography>
        </Stack>
      ) : (
        "AI"
      ),
  ],
  ["Commercial deviations", (q) => <Lines items={q.deviations} />],
  [
    "Differs from ERP",
    (q) => (
      <Lines
        items={(q.checks || [])
          .filter((c) => c.level === "problem")
          .map((c) => c.text)}
      />
    ),
  ],
];

function ProductTable({ p, choice, rfqs, onOrder, onFile }) {
  const quotes = [...p.quotes].sort(
    (a, b) =>
      (b.vendor === choice?.vendor) - (a.vendor === choice?.vendor) ||
      a.total_incl_gst - b.total_incl_gst,
  );
  const asked = Object.entries(LABELS).filter(([k]) => p.requirement?.[k]);
  const best = (q) =>
    q.vendor === choice?.vendor
      ? { bgcolor: "rgba(95, 211, 74, 0.10)" }
      : undefined;
  return (
    <SectionCard
      title={`${p.product} × ${num(p.qty)}${p.required_by ? ` · required by ${d(p.required_by)}` : ""}`}
    >
      <Typography color="text.secondary">
        <b>Asked for:</b>{" "}
        {asked.length
          ? asked.map(([k, v]) => `${v}: ${p.requirement[k]}`).join(" · ")
          : "no special requirements"}
      </Typography>
      <TableContainer>
        <Table size="small" sx={{ "& td, & th": { verticalAlign: "top" } }}>
          <TableHead>
            <TableRow>
              <TableCell sx={{ width: 190 }} />
              {quotes.map((q) => (
                <TableCell key={q.rfq} sx={{ minWidth: 240, ...best(q) }}>
                  <Typography sx={{ fontWeight: 700 }}>{q.vendor}</Typography>
                  <Stack
                    direction="row"
                    sx={{ flexWrap: "wrap", gap: 0.5, mt: 0.5 }}
                  >
                    <Chip
                      size="small"
                      variant="outlined"
                      color="primary"
                      label={q.rfq}
                      clickable={!!rfqs[q.rfq]}
                      onClick={
                        rfqs[q.rfq] ? () => onOrder(rfqs[q.rfq].id) : undefined
                      }
                    />
                    {q.vendor === choice?.vendor && (
                      <Chip size="small" color="success" label="Recommended" />
                    )}
                  </Stack>
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {ROWS.map(([label, cell]) => (
              <TableRow key={label}>
                <TableCell sx={{ fontWeight: 700 }}>{label}</TableCell>
                {quotes.map((q) => (
                  <TableCell key={q.rfq} sx={best(q)}>
                    {cell(q)}
                  </TableCell>
                ))}
              </TableRow>
            ))}
            <TableRow>
              <TableCell sx={{ fontWeight: 700 }}>Original quotation</TableCell>
              {quotes.map((q) => (
                <TableCell key={q.rfq} sx={best(q)}>
                  <Stack spacing={0.5} sx={{ alignItems: "flex-start" }}>
                    {(rfqs[q.rfq]?.files || []).map((f) => (
                      <Button
                        key={f.id}
                        size="small"
                        startIcon={<AttachFileIcon />}
                        onClick={() => onFile(f)}
                        sx={{ textTransform: "none", textAlign: "left" }}
                      >
                        {f.name}
                      </Button>
                    ))}
                    {!rfqs[q.rfq]?.files?.length && "Not attached yet"}
                  </Stack>
                </TableCell>
              ))}
            </TableRow>
          </TableBody>
        </Table>
      </TableContainer>
      {p.no_reply?.length > 0 && (
        <Alert severity="info" variant="outlined">
          No quotation from: {p.no_reply.join(", ")}
        </Alert>
      )}
      {choice && (
        <Alert severity="success" variant="outlined">
          <b>
            Recommended: {choice.vendor} ({choice.rfq}),{" "}
            {inr(choice.total_incl_gst)} incl. GST.
          </b>{" "}
          {choice.reason}
        </Alert>
      )}
    </SectionCard>
  );
}

export default function QuotationDetailPage() {
  const { workflow } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [x, setX] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      setX((await api.get(`/analysis/${workflow}`)).data);
    } catch (e) {
      setError(errorText(e));
    }
  }, [workflow]);
  useEffect(() => {
    setX(null);
    load();
  }, [load]);

  // PDFs and photos open in a new tab, everything else is downloaded
  const openFile = async (url, name) => {
    setError("");
    setBusy(true);
    try {
      const { data } = await api.get(url, { responseType: "blob" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(data);
      if (/^(application\/pdf|image\/(png|jpeg))$/.test(data.type))
        link.target = "_blank";
      else link.download = name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    } catch (e) {
      setError(
        `Could not open ${name}: ${e.response?.status === 404 ? "document not found" : e.message}`,
      );
    } finally {
      setBusy(false);
    }
  };

  const mayApprove =
    x?.status === "waiting" &&
    can(user, "approve.uc1") &&
    can(user, "approvals.view");
  // After a rejection the RFQs stay open in the ERP until somebody closes them
  const openRfqs =
    x && x.status !== "waiting"
      ? Object.entries(x.rfqs || {})
          .filter(([, r]) => r.state === "draft" || r.state === "sent")
          .map(([reference, r]) => ({ id: r.id, reference, state: r.state }))
      : [];
  const quotes = x ? x.comparison.reduce((n, p) => n + p.quotes.length, 0) : 0;

  return (
    <Stack spacing={1.5}>
      <PageHeader
        title="Quotation Analysis"
        subtitle={
          x
            ? `${x.origin?.replace("UC1 ", "") || workflow} · compared ${dt(x.created)}`
            : workflow
        }
        onRefresh={load}
        actions={<DetailActions backTo="/purchase/analysis" />}
      />
      {error && <Alert severity="error">{error}</Alert>}
      {!x && !error && (
        <Box sx={{ display: "flex", justifyContent: "center", p: 6 }}>
          <CircularProgress />
        </Box>
      )}
      {x && (
        <>
          <Box
            sx={{
              display: "flex",
              gap: 1.5,
              alignItems: "center",
              flexWrap: "wrap",
            }}
          >
            <AnalysisStatus status={x.status} label={x.status_label} />
            <Typography color="text.secondary" sx={{ flexGrow: 1 }}>
              {x.decision
                ? `${x.decision.by} · ${dt(x.decision.at)}${x.decision.comment ? ` · "${x.decision.comment}"` : ""}`
                : "This is a recommendation only. The supplier is selected after approval."}
            </Typography>
            <Button
              variant="outlined"
              startIcon={<PictureAsPdfIcon />}
              disabled={busy}
              onClick={() =>
                openFile(
                  `/analysis/${workflow}/report`,
                  `Supplier_Comparison_${workflow}.pdf`,
                )
              }
            >
              Report PDF
            </Button>
            <CancelOrders orders={openRfqs} onDone={load} />
            {mayApprove && (
              <Button
                variant="contained"
                startIcon={<GavelIcon />}
                onClick={() =>
                  window.dispatchEvent(new Event("vaahini:open-approvals"))
                }
              >
                Approve or reject
              </Button>
            )}
          </Box>
          <Box
            sx={{
              display: "grid",
              gap: 1.5,
              gridTemplateColumns: {
                xs: "repeat(2, 1fr)",
                md: "repeat(4, 1fr)",
              },
            }}
          >
            <StatTile
              label="Recommended total"
              value={inr(x.grand_total)}
              tone="good"
              hint="incl. GST"
            />
            <StatTile label="Products" value={num(x.comparison.length)} />
            <StatTile label="Quotations" value={num(quotes)} />
            <StatTile
              label="Warnings"
              value={num(x.warnings?.length)}
              tone={x.warnings?.length ? "warn" : "good"}
            />
          </Box>
          {x.summary && (
            <SectionCard title="Summary">
              <Typography>{x.summary}</Typography>
            </SectionCard>
          )}
          {x.comparison.map((p) => (
            <ProductTable
              key={p.product_code}
              p={p}
              choice={x.selection.find(
                (s) => s.product_code === p.product_code,
              )}
              rfqs={x.rfqs || {}}
              onOrder={(id) => navigate(`/purchase/order/${id}`)}
              onFile={(f) => openFile(`/analysis/files/${f.id}`, f.name)}
            />
          ))}
          <Box
            sx={{
              display: "grid",
              gap: 1.5,
              gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" },
            }}
          >
            <SectionCard title="Risks to Watch">
              {x.risks?.length
                ? x.risks.map((r) => <Typography key={r}>{r}</Typography>)
                : "No specific risks noted."}
            </SectionCard>
            <SectionCard title="Automated Checks">
              <Lines items={x.warnings} />
            </SectionCard>
          </Box>
        </>
      )}
    </Stack>
  );
}
