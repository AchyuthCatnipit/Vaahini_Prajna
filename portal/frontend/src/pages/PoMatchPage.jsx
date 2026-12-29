import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert,
  Box,
  Chip,
  Stack,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from "@mui/material";
import DataGrid from "../components/AppGrid";
import api, { errorText } from "../api";
import PageHeader from "../components/PageHeader";
import DetailActions from "../components/DetailActions";
import { SectionCard, StatTile } from "../components/Section";
import { inr, num } from "../utils/format";

const VIEWS = {
  all: "All",
  mismatch: "Mismatch",
  invoice: "Waiting for invoice",
  delivery: "Waiting for delivery",
  matched: "Matched",
};
const small = { fontSize: "0.85rem", lineHeight: 1.4 };
const q = (v) => (v == null ? "-" : num(v));

function Status({ label, tone }) {
  if (!label || label === "-")
    return (
      <Typography sx={small} color="text.secondary">
        -
      </Typography>
    );
  return (
    <Tooltip title={label}>
      <Chip
        size="small"
        variant={tone === "success" ? "filled" : "outlined"}
        color={tone === "default" ? "default" : tone}
        label={label}
        sx={{ maxWidth: "100%" }}
      />
    </Tooltip>
  );
}

export default function PoMatchPage() {
  const navigate = useNavigate();
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [view, setView] = useState("all");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setRows((await api.get("/purchase/match")).data);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const is = {
    matched: (r) =>
      r.overall_tone === "success" || r.overall_tone === "warning",
    mismatch: (r) => r.overall_tone === "error",
    invoice: (r) =>
      r.overall === "Waiting for invoice" || r.overall === "Partly invoiced",
    delivery: (r) => r.overall === "Waiting for delivery",
  };
  const count = (fn) => rows.filter(fn).length;
  const okToPay = count((r) => r.overall_tone === "success");
  const holdAmount = rows
    .filter(is.mismatch)
    .reduce((s, r) => s + (r.invoiced || 0) * (r.bill_price || 0), 0);

  const shown = useMemo(
    () => (view === "all" ? rows : rows.filter(is[view])),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [rows, view],
  );

  return (
    <Stack spacing={1.5}>
      <PageHeader
        title="3-Way Match: PO · Goods Receipt · Invoice"
        subtitle="Pay a vendor only when the purchase order, the goods received and the vendor's invoice agree on quantity and price"
        onRefresh={load}
        actions={<DetailActions backTo="/purchase" />}
      />
      {error && <Alert severity="error">{error}</Alert>}

      <Box
        sx={{
          display: "grid",
          gap: 1.5,
          gridTemplateColumns: {
            xs: "repeat(2, 1fr)",
            md: "repeat(3, 1fr)",
            lg: "repeat(6, 1fr)",
          },
        }}
      >
        <StatTile
          label="PO Lines"
          value={num(rows.length)}
          hint="confirmed POs"
          onClick={() => setView("all")}
        />
        <StatTile
          label="3-Way Matched"
          value={num(okToPay)}
          tone="good"
          hint="OK to pay"
          onClick={() => setView("matched")}
        />
        <StatTile
          label="Mismatch"
          value={num(count(is.mismatch))}
          tone={count(is.mismatch) ? "danger" : "good"}
          hint="hold payment"
          onClick={() => setView("mismatch")}
        />
        <StatTile
          label="Amount on Hold"
          value={inr(holdAmount)}
          tone={holdAmount ? "danger" : undefined}
          hint="billed on mismatched lines"
        />
        <StatTile
          label="Waiting for Invoice"
          value={num(count(is.invoice))}
          hint="goods received, not billed"
          onClick={() => setView("invoice")}
        />
        <StatTile
          label="Waiting for Delivery"
          value={num(count(is.delivery))}
          hint="nothing received yet"
          onClick={() => setView("delivery")}
        />
      </Box>

      <SectionCard
        title="Match by PO Line"
        action={
          <ToggleButtonGroup
            exclusive
            size="small"
            color="primary"
            value={view}
            onChange={(_, v) => v && setView(v)}
          >
            {Object.entries(VIEWS).map(([k, v]) => (
              <ToggleButton key={k} value={k} sx={{ py: 0.25 }}>
                {v}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        }
      >
        <Typography variant="body2" color="text.secondary">
          Check 1: received vs ordered · Check 2: billed vs received · Check 3:
          billed price vs PO price (±1% or ₹1 allowed). Vendor bills come from
          Odoo, so bills from the invoice use case appear here automatically.
        </Typography>
        <Box sx={{ height: "calc(100vh - 400px)", minHeight: 420 }}>
          <DataGrid
            rows={shown}
            loading={loading}
            density="compact"
            disableRowSelectionOnClick
            getRowHeight={() => "auto"}
            columnHeaderHeight={40}
            initialState={{ pagination: { paginationModel: { pageSize: 25 } } }}
            pageSizeOptions={[25, 50, 100]}
            sx={{
              border: 0,
              "& .MuiDataGrid-cell": {
                py: 0.75,
                display: "flex",
                alignItems: "center",
              },
            }}
            columns={[
              {
                field: "po",
                headerName: "PO",
                width: 105,
                renderCell: (p) => (
                  <Chip
                    size="small"
                    variant="outlined"
                    color="primary"
                    label={p.row.po}
                    clickable
                    onClick={() => navigate(`/purchase/order/${p.row.po_id}`)}
                    sx={{ height: 22, fontSize: "0.78rem" }}
                  />
                ),
              },
              { field: "vendor", headerName: "Vendor", width: 170 },
              {
                field: "product",
                headerName: "Product",
                flex: 1,
                minWidth: 190,
                renderCell: (p) => (
                  <Typography sx={{ ...small, whiteSpace: "normal" }}>
                    {p.row.product}
                  </Typography>
                ),
              },
              {
                field: "ordered",
                headerName: "Ordered",
                width: 85,
                type: "number",
                renderCell: (p) => q(p.row.ordered),
              },
              {
                field: "received",
                headerName: "Received",
                width: 90,
                type: "number",
                renderCell: (p) => q(p.row.received),
              },
              {
                field: "invoiced",
                headerName: "Billed",
                width: 80,
                type: "number",
                renderCell: (p) => q(p.row.invoiced),
              },
              {
                field: "po_price",
                headerName: "PO Price",
                width: 105,
                type: "number",
                renderCell: (p) => inr(p.row.po_price),
              },
              {
                field: "bill_price",
                headerName: "Bill Price",
                width: 105,
                type: "number",
                renderCell: (p) =>
                  p.row.bill_price == null ? "-" : inr(p.row.bill_price),
              },
              {
                field: "bills",
                headerName: "Bill No.",
                width: 150,
                sortable: false,
                valueGetter: (v) => (v || []).join(", "),
                renderCell: (p) => (
                  <Typography sx={{ ...small, whiteSpace: "normal" }}>
                    {p.row.bills.length ? p.row.bills.join(", ") : "-"}
                  </Typography>
                ),
              },
              {
                field: "receipt_check",
                headerName: "1. Receipt vs PO",
                width: 185,
                renderCell: (p) => (
                  <Status
                    label={p.row.receipt_check}
                    tone={p.row.receipt_tone}
                  />
                ),
              },
              {
                field: "invoice_check",
                headerName: "2. Invoice vs Receipt",
                width: 195,
                renderCell: (p) => (
                  <Status
                    label={p.row.invoice_check}
                    tone={p.row.invoice_tone}
                  />
                ),
              },
              {
                field: "price_check",
                headerName: "3. Invoice vs PO Price",
                width: 195,
                renderCell: (p) => (
                  <Status label={p.row.price_check} tone={p.row.price_tone} />
                ),
              },
              {
                field: "overall",
                headerName: "Result",
                width: 210,
                renderCell: (p) => (
                  <Status label={p.row.overall} tone={p.row.overall_tone} />
                ),
              },
            ]}
          />
        </Box>
      </SectionCard>
    </Stack>
  );
}
