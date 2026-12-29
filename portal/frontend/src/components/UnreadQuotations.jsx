import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  Stack,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import AttachFileIcon from "@mui/icons-material/AttachFile";
import EditNoteIcon from "@mui/icons-material/EditNote";
import api, { errorText } from "../api";
import { useAuth } from "../auth/AuthContext";
import { can } from "../auth/permissions";
import CancelOrders from "./CancelOrders";
import { SectionCard } from "./Section";
import { d, num } from "../utils/format";

const STATUS = {
  failed: ["AI could not read it", "error"],
  received: ["Received - AI is reading it", "info"],
  waiting: ["No reply yet", "default"],
};
const SOURCES = ["Vendor's document", "Vendor's email", "Phone call", "Other"];

// FastAPI sends a list for a wrong field and a text for everything else
const message = (e) => {
  const x = errorText(e);
  if (!Array.isArray(x)) return String(x);
  return x
    .map((i) => `${String(i.loc?.at(-1) ?? "").replace(/_/g, " ")}: ${i.msg}`)
    .join("; ");
};
const number = (v) => (v === "" ? null : Number(v));

function EnterDialog({ item, onClose, onSaved }) {
  const [form, setForm] = useState({
    gst_included: "",
    source: "",
    note: "",
    supplier_gstin: "",
    payment_terms: "",
    freight: "",
    validity_days: "",
  });
  const [lines, setLines] = useState(
    item.lines.map((l) => ({
      line_id: l.line_id,
      unit_price: "",
      discount_percent: "",
      quoted_qty: String(l.qty),
      gst_percent: "",
      delivery_days: "",
      available: true,
      specification: "",
      warranty: "",
    })),
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const setLine = (i, patch) =>
    setLines((all) => all.map((l, n) => (n === i ? { ...l, ...patch } : l)));
  const field = (i, key, label, extra = {}) => (
    <TextField
      size="small"
      label={label}
      value={lines[i][key]}
      onChange={(e) => setLine(i, { [key]: e.target.value })}
      {...extra}
    />
  );
  const numeric = { type: "number", slotProps: { htmlInput: { min: 0, step: "any" } } };

  const priced = lines.filter((l) => l.unit_price !== "");
  const ready =
    form.source &&
    form.gst_included !== "" &&
    priced.length > 0 &&
    priced.every((l) => l.delivery_days !== "");

  const openDocument = async (name) => {
    setError("");
    try {
      const { data } = await api.get(`/analysis/unread/${item.rfq}/document`, {
        params: { name },
        responseType: "blob",
      });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(data);
      if (/^(application\/pdf|image\/(png|jpeg))$/.test(data.type))
        link.target = "_blank";
      else link.download = name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    } catch (e) {
      setError(`Could not open ${name}: ${e.message}`);
    }
  };

  const save = async () => {
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post(`/analysis/unread/${item.rfq}`, {
        ...form,
        gst_included: form.gst_included === "yes",
        validity_days: number(form.validity_days),
        lines: lines.map((l) => ({
          ...l,
          unit_price: number(l.unit_price),
          discount_percent: number(l.discount_percent) ?? 0,
          quoted_qty: number(l.quoted_qty),
          gst_percent: number(l.gst_percent),
          delivery_days: number(l.delivery_days),
        })),
      });
      onSaved(item, data);
    } catch (e) {
      setError(message(e));
      setBusy(false);
    }
  };

  return (
    <Dialog open onClose={busy ? undefined : onClose} maxWidth="lg" fullWidth>
      <DialogTitle>
        Enter quotation · {item.vendor} · {item.rfq}
      </DialogTitle>
      <DialogContent dividers>
        <Stack spacing={2}>
          {(item.email || item.files.length > 0) && (
            <SectionCard title="What the Vendor Sent">
              {item.files.length > 0 && (
                <Stack direction="row" sx={{ flexWrap: "wrap", gap: 1 }}>
                  {item.files.map((f) => (
                    <Button
                      key={f}
                      size="small"
                      variant="outlined"
                      startIcon={<AttachFileIcon />}
                      onClick={() => openDocument(f)}
                      sx={{ textTransform: "none" }}
                    >
                      {f}
                    </Button>
                  ))}
                </Stack>
              )}
              {item.email && (
                <Typography
                  variant="body2"
                  sx={{
                    whiteSpace: "pre-wrap",
                    maxHeight: 180,
                    overflow: "auto",
                  }}
                >
                  {item.email}
                </Typography>
              )}
            </SectionCard>
          )}
          <Box
            sx={{
              display: "grid",
              gap: 1.5,
              gridTemplateColumns: { xs: "1fr", md: "1fr 1fr 2fr" },
            }}
          >
            <TextField
              select
              required
              size="small"
              label="Do the prices include GST?"
              value={form.gst_included}
              onChange={set("gst_included")}
            >
              <MenuItem value="no">No, GST is extra</MenuItem>
              <MenuItem value="yes">Yes, GST is included</MenuItem>
            </TextField>
            <TextField
              select
              required
              size="small"
              label="Where is this from?"
              value={form.source}
              onChange={set("source")}
            >
              {SOURCES.map((s) => (
                <MenuItem key={s} value={s}>
                  {s}
                </MenuItem>
              ))}
            </TextField>
            <TextField
              size="small"
              label="Note (e.g. who you spoke to)"
              value={form.note}
              onChange={set("note")}
              slotProps={{ htmlInput: { maxLength: 200 } }}
            />
          </Box>
          {item.lines.map((l, i) => (
            <SectionCard key={l.line_id} title={`${l.product} × ${num(l.qty)}`}>
              {Object.values(l.asked).some(Boolean) && (
                <Typography variant="body2" color="text.secondary">
                  <b>Asked for:</b>{" "}
                  {[
                    l.asked.specification,
                    l.asked.warranty && `warranty ${l.asked.warranty}`,
                    l.asked.payment_terms && `payment ${l.asked.payment_terms}`,
                    l.asked.required_by && `by ${d(l.asked.required_by)}`,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </Typography>
              )}
              <Box
                sx={{
                  display: "grid",
                  gap: 1.5,
                  pt: 0.5,
                  gridTemplateColumns: {
                    xs: "1fr 1fr",
                    md: "repeat(5, 1fr) auto",
                  },
                }}
              >
                {field(i, "unit_price", "Price per unit (Rs)", {
                  ...numeric,
                  helperText: "Leave empty if not quoted",
                })}
                {field(i, "delivery_days", "Delivery (days)", {
                  ...numeric,
                  required: lines[i].unit_price !== "",
                })}
                {field(i, "gst_percent", "GST %", numeric)}
                {field(i, "discount_percent", "Discount %", numeric)}
                {field(i, "quoted_qty", "Quoted quantity", numeric)}
                <FormControlLabel
                  label="In stock"
                  control={
                    <Switch
                      checked={lines[i].available}
                      onChange={(e) =>
                        setLine(i, { available: e.target.checked })
                      }
                    />
                  }
                />
              </Box>
              <Box
                sx={{
                  display: "grid",
                  gap: 1.5,
                  gridTemplateColumns: { xs: "1fr", md: "2fr 1fr" },
                }}
              >
                {field(i, "specification", "Specification offered", {
                  slotProps: { htmlInput: { maxLength: 200 } },
                })}
                {field(i, "warranty", "Warranty", {
                  slotProps: { htmlInput: { maxLength: 100 } },
                })}
              </Box>
            </SectionCard>
          ))}
          <Box
            sx={{
              display: "grid",
              gap: 1.5,
              gridTemplateColumns: { xs: "1fr", md: "repeat(4, 1fr)" },
            }}
          >
            <TextField
              size="small"
              label="Payment terms"
              value={form.payment_terms}
              onChange={set("payment_terms")}
              slotProps={{ htmlInput: { maxLength: 100 } }}
            />
            <TextField
              size="small"
              label="Freight"
              value={form.freight}
              onChange={set("freight")}
              slotProps={{ htmlInput: { maxLength: 100 } }}
            />
            <TextField
              size="small"
              label="Vendor GSTIN"
              value={form.supplier_gstin}
              onChange={set("supplier_gstin")}
              slotProps={{ htmlInput: { maxLength: 20 } }}
            />
            <TextField
              size="small"
              type="number"
              label="Valid for (days)"
              value={form.validity_days}
              onChange={set("validity_days")}
              slotProps={{ htmlInput: { min: 1 } }}
            />
          </Box>
          {error && <Alert severity="error">{error}</Alert>}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button variant="contained" onClick={save} disabled={!ready || busy}>
          {busy ? "Saving..." : "Save quotation"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}

export default function UnreadQuotations({ refresh }) {
  const { user } = useAuth();
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(null);

  const load = useCallback(async () => {
    try {
      setRows((await api.get("/analysis/unread")).data);
      setError("");
    } catch (e) {
      setError(message(e));
    }
  }, []);
  useEffect(() => {
    load();
  }, [load, refresh]);

  const onSaved = (item, data) => {
    setOpen(null);
    setSaved({ item, ...data });
    load();
  };

  return (
    <>
      {error && <Alert severity="error">{error}</Alert>}
      {saved && (
        <Alert
          severity={
            saved.checks.some((c) => c.level === "problem")
              ? "warning"
              : "success"
          }
          onClose={() => setSaved(null)}
        >
          <b>
            Quotation of {saved.item.vendor} ({saved.item.rfq}) saved.
          </b>{" "}
          {saved.approval_waiting
            ? "Another supplier selection is waiting for approval. The comparison starts after that decision."
            : "The comparison starts by itself when all vendors have answered."}
          {saved.checks.map((c) => (
            <Typography key={c.text} variant="body2">
              {c.level === "problem" ? "Differs from ERP: " : "Please check: "}
              {c.text}
            </Typography>
          ))}
        </Alert>
      )}
      {rows.length > 0 && (
        <SectionCard title="Waiting for a Quotation">
          <TableContainer sx={{ maxHeight: 260 }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell>RFQ</TableCell>
                  <TableCell>Vendor</TableCell>
                  <TableCell>Products</TableCell>
                  <TableCell>Request</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell />
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.rfq}>
                    <TableCell>{r.rfq}</TableCell>
                    <TableCell>{r.vendor}</TableCell>
                    <TableCell>
                      {r.lines
                        .map((l) => `${l.product} × ${num(l.qty)}`)
                        .join(", ")}
                    </TableCell>
                    <TableCell>{r.request}</TableCell>
                    <TableCell>
                      <Chip
                        size="small"
                        variant="outlined"
                        label={STATUS[r.status][0]}
                        color={STATUS[r.status][1]}
                      />
                    </TableCell>
                    <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                      <CancelOrders
                        size="small"
                        orders={[
                          { id: r.id, reference: r.rfq, state: "sent" },
                        ]}
                        onDone={load}
                      />{" "}
                      {can(user, "quotes.enter") && (
                        <Button
                          size="small"
                          variant={
                            r.status === "failed" ? "contained" : "outlined"
                          }
                          startIcon={<EditNoteIcon />}
                          onClick={() => setOpen(r)}
                          sx={{ whiteSpace: "nowrap" }}
                        >
                          Enter quotation
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        </SectionCard>
      )}
      {open && (
        <EnterDialog
          key={open.rfq}
          item={open}
          onClose={() => setOpen(null)}
          onSaved={onSaved}
        />
      )}
    </>
  );
}
