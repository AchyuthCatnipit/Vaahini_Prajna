import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import EditIcon from "@mui/icons-material/Edit";
import ArchiveIcon from "@mui/icons-material/Archive";
import UnarchiveIcon from "@mui/icons-material/Unarchive";
import api, { errorText } from "../api";
import { useAuth } from "../auth/AuthContext";
import { can } from "../auth/permissions";

const LABELS = {
  name: "Name",
  email: "Email",
  phone: "Phone",
  street: "Address",
  city: "City",
  zip: "PIN code",
  state_id: "State",
  gstin: "GSTIN",
  code: "Product code",
  uom_id: "Unit",
  gst_rate: "GST",
  min_qty: "Minimum quantity",
  max_qty: "Maximum stock",
  cost: "Cost price",
  price: "Price",
  lead_days: "Delivery days",
};

// The server answers with a text, or with a list of fields that are not right
const problem = (e) => {
  const x = errorText(e);
  if (!Array.isArray(x)) return x;
  return x
    .map((i) => {
      const field = LABELS[i.loc?.[i.loc.length - 1]] || "A field";
      return `${field}: ${i.msg.replace(/^Value error, /, "")}`;
    })
    .join(". ");
};

const twoColumns = {
  display: "grid",
  gap: 2,
  gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" },
};
const wide = { gridColumn: "1 / -1" };

function FormDialog({
  title,
  open,
  onClose,
  onSave,
  ready,
  valid,
  extra,
  children,
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (open) setError("");
  }, [open]);

  const run = async (fn) => {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={busy ? undefined : onClose}
      maxWidth="sm"
      fullWidth
    >
      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          if (valid && !busy) run(onSave);
        }}
      >
        <DialogTitle>{title}</DialogTitle>
        <DialogContent dividers>
          {error && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {error}
            </Alert>
          )}
          {ready ? (
            children
          ) : (
            <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
              <CircularProgress />
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          {extra && <Box sx={{ mr: "auto" }}>{extra(run, busy)}</Box>}
          <Button onClick={onClose} disabled={busy}>
            Close
          </Button>
          <Button
            type="submit"
            variant="contained"
            disabled={busy || !ready || !valid}
          >
            {busy ? "Saving..." : "Save"}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

// Loads the lists and the current values each time the form is opened
function useForm(open, path, empty) {
  const [options, setOptions] = useState(null);
  const [form, setForm] = useState(null);
  const [loadError, setLoadError] = useState("");
  useEffect(() => {
    if (!open) return;
    let alive = true;
    setForm(null);
    setLoadError("");
    Promise.all([
      api.get("/master/options"),
      path ? api.get(path) : { data: empty },
    ])
      .then(([o, f]) => {
        if (!alive) return;
        setOptions(o.data);
        setForm({ ...empty, ...f.data });
      })
      .catch((e) => alive && setLoadError(problem(e)));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, path]);

  const field = (name, props = {}) => ({
    label: LABELS[name],
    value: form?.[name] ?? "",
    onChange: (e) => setForm((f) => ({ ...f, [name]: e.target.value })),
    fullWidth: true,
    ...props,
  });
  return { options, form, setForm, field, loadError };
}

const number = (min, step) => ({
  type: "number",
  slotProps: { htmlInput: { min, step } },
});
const notNegative = (v) => v !== "" && v != null && Number(v) >= 0;

// ------------------------------------------------------------------ vendor
const NEW_VENDOR = {
  name: "",
  email: "",
  phone: "",
  street: "",
  city: "",
  zip: "",
  state_id: "",
  gstin: "",
};

export function VendorButton({ vendorId, onSaved }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const { options, form, field, loadError } = useForm(
    open,
    vendorId ? `/master/vendors/${vendorId}` : null,
    NEW_VENDOR,
  );
  if (!can(user, "master.edit")) return null;

  const save = async () => {
    const body = Object.fromEntries(
      Object.keys(NEW_VENDOR).map((k) => [k, form[k]]),
    );
    if (vendorId) {
      await api.put(`/master/vendors/${vendorId}`, body);
      setOpen(false);
      onSaved?.();
    } else {
      const { data } = await api.post("/master/vendors", body);
      navigate(`/purchase/vendor/${data.id}`);
    }
  };

  return (
    <>
      <Button
        variant={vendorId ? "outlined" : "contained"}
        startIcon={vendorId ? <EditIcon /> : <AddIcon />}
        onClick={() => setOpen(true)}
      >
        {vendorId ? "Edit vendor" : "Add vendor"}
      </Button>
      <FormDialog
        title={vendorId ? "Edit vendor" : "Add vendor"}
        open={open}
        onClose={() => setOpen(false)}
        onSave={save}
        ready={!!form || !!loadError}
        valid={form && form.name.trim() && form.email.trim() && form.state_id}
      >
        {loadError && <Alert severity="error">{loadError}</Alert>}
        {form && (
          <Box sx={twoColumns}>
            <TextField required sx={wide} {...field("name")} />
            <TextField
              required
              {...field("email")}
              helperText="RFQs go here, and quotations are recognised by it"
            />
            <TextField {...field("phone")} />
            <TextField sx={wide} {...field("street")} />
            <TextField {...field("city")} />
            <TextField {...field("zip")} />
            <TextField required select {...field("state_id")}>
              {options.states.map((s) => (
                <MenuItem key={s.id} value={s.id}>
                  {s.name}
                </MenuItem>
              ))}
            </TextField>
            <TextField
              {...field("gstin")}
              helperText="Used to check the vendor's quotations"
            />
          </Box>
        )}
      </FormDialog>
    </>
  );
}

// ------------------------------------------------------------------ product
const NEW_PRODUCT = {
  code: "",
  name: "",
  uom_id: "",
  gst_rate: 18,
  min_qty: 0,
  max_qty: 0,
  cost: 0,
};

export function ProductButton({ productId, onSaved }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [warning, setWarning] = useState(null);
  const { options, form, setForm, field, loadError } = useForm(
    open,
    productId ? `/master/products/${productId}` : null,
    NEW_PRODUCT,
  );
  // "Units" is the usual choice for a new product
  useEffect(() => {
    if (!productId && form && !form.uom_id && options) {
      const unit = options.units.find((u) => /^units?$/i.test(u.name));
      if (unit) setForm((f) => ({ ...f, uom_id: unit.id }));
    }
  }, [productId, form, options, setForm]);
  if (!can(user, "master.edit")) return null;

  const finish = (id) => {
    setWarning(null);
    setOpen(false);
    if (productId) onSaved?.();
    else navigate(`/inventory/product/${id}`);
  };
  const save = async () => {
    const body = Object.fromEntries(
      Object.keys(NEW_PRODUCT).map((k) => [k, form[k] ?? NEW_PRODUCT[k]]),
    );
    const { data } = productId
      ? await api.put(`/master/products/${productId}`, body)
      : await api.post("/master/products", body);
    if (data.warning) setWarning({ id: data.id, text: data.warning });
    else finish(data.id);
  };
  const tooLow = form && Number(form.max_qty) < Number(form.min_qty);

  return (
    <>
      <Button
        variant={productId ? "outlined" : "contained"}
        startIcon={productId ? <EditIcon /> : <AddIcon />}
        onClick={() => setOpen(true)}
      >
        {productId ? "Edit product" : "Add product"}
      </Button>
      <FormDialog
        title={productId ? "Edit product" : "Add product"}
        open={open && !warning}
        onClose={() => setOpen(false)}
        onSave={save}
        ready={!!form || !!loadError}
        valid={
          form &&
          form.name.trim() &&
          (productId || form.code.trim()) &&
          form.uom_id &&
          form.gst_rate !== null &&
          form.gst_rate !== "" &&
          notNegative(form.min_qty) &&
          notNegative(form.max_qty) &&
          notNegative(form.cost) &&
          !tooLow
        }
      >
        {loadError && <Alert severity="error">{loadError}</Alert>}
        {form && (
          <Box sx={twoColumns}>
            <TextField
              required
              {...field("code")}
              disabled={!!productId}
              helperText={
                productId ? "The code cannot be changed" : "For example P013"
              }
            />
            <TextField required {...field("name")} />
            <TextField required select {...field("uom_id")}>
              {options.units.map((u) => (
                <MenuItem key={u.id} value={u.id}>
                  {u.name}
                </MenuItem>
              ))}
            </TextField>
            <TextField required select {...field("gst_rate")}>
              {options.gst_rates.map((r) => (
                <MenuItem key={r} value={r}>
                  {r}%
                </MenuItem>
              ))}
            </TextField>
            <TextField
              {...field("min_qty", number(0, "any"))}
              label="Minimum stock"
              helperText="Below this, the bot suggests a reorder"
            />
            <TextField
              {...field("max_qty", number(0, "any"))}
              error={tooLow}
              helperText={
                tooLow
                  ? "Must not be lower than the minimum"
                  : "A reorder fills the stock up to this"
              }
            />
            {!productId && (
              <TextField
                {...field("cost", number(0, "any"))}
                label="Cost price per unit (Rs)"
              />
            )}
          </Box>
        )}
      </FormDialog>
      <Dialog open={!!warning}>
        <DialogTitle>Partly saved</DialogTitle>
        <DialogContent>
          <Alert severity="warning">{warning?.text}</Alert>
        </DialogContent>
        <DialogActions>
          <Button variant="contained" onClick={() => finish(warning.id)}>
            OK
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

// ------------------------------------------------------------------ price
// Add: give vendorId or productId, the other one is chosen in the form. Change: give price.
export function PriceButton({ vendorId, productId, price, title, onSaved }) {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [remove, setRemove] = useState(false);
  const start = price
    ? {
        price: price.price,
        lead_days: price.lead_days,
        min_qty: price.min_qty ?? 0,
      }
    : { price: "", lead_days: "", min_qty: 1, other: null };
  const { options, form, setForm, field, loadError } = useForm(
    open,
    null,
    start,
  );
  if (!can(user, "master.edit")) return null;

  const done = () => {
    setOpen(false);
    onSaved?.();
  };
  const save = async () => {
    const body = {
      price: form.price,
      lead_days: form.lead_days,
      min_qty: form.min_qty,
    };
    if (price) await api.put(`/master/prices/${price.id}`, body);
    else
      await api.post("/master/prices", {
        ...body,
        vendor_id: vendorId ?? form.other.id,
        product_id: productId ?? form.other.id,
      });
    done();
  };

  return (
    // The button sits in table rows that open a page when clicked
    <span onClick={(e) => e.stopPropagation()}>
      <Button
        size="small"
        variant={price ? "text" : "outlined"}
        startIcon={price ? <EditIcon /> : <AddIcon />}
        onClick={() => {
          setRemove(false);
          setOpen(true);
        }}
      >
        {price ? "Edit" : vendorId ? "Add product price" : "Add vendor"}
      </Button>
      <FormDialog
        title={price ? "Edit price" : "Add price"}
        open={open}
        onClose={() => setOpen(false)}
        onSave={save}
        ready={!!form || !!loadError}
        valid={
          form &&
          Number(form.price) > 0 &&
          notNegative(form.lead_days) &&
          Number.isInteger(Number(form.lead_days)) &&
          notNegative(form.min_qty) &&
          (price || form.other)
        }
        extra={
          price &&
          ((run, busy) => (
            <Button
              color="error"
              disabled={busy}
              onClick={() =>
                remove
                  ? run(async () => {
                      await api.delete(`/master/prices/${price.id}`);
                      done();
                    })
                  : setRemove(true)
              }
            >
              {remove ? "Yes, remove this price" : "Remove"}
            </Button>
          ))
        }
      >
        {loadError && <Alert severity="error">{loadError}</Alert>}
        {form && (
          <Box sx={twoColumns}>
            {price ? (
              <Typography sx={wide}>{title}</Typography>
            ) : (
              <Autocomplete
                sx={wide}
                options={vendorId ? options.products : options.vendors}
                getOptionLabel={(x) => x.name}
                isOptionEqualToValue={(a, b) => a.id === b.id}
                value={form.other ?? null}
                onChange={(_, v) => setForm((f) => ({ ...f, other: v }))}
                renderInput={(p) => (
                  <TextField
                    {...p}
                    required
                    label={vendorId ? "Product" : "Vendor"}
                  />
                )}
              />
            )}
            <TextField
              required
              {...field("price", number(0, "any"))}
              label="Price per unit, without GST (Rs)"
            />
            <TextField required {...field("lead_days", number(0, 1))} />
            <TextField {...field("min_qty", number(0, "any"))} />
          </Box>
        )}
      </FormDialog>
    </span>
  );
}

// ------------------------------------------------------------------ archive
// kind: "vendors" or "products"
export function ArchiveButton({ kind, id, name }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!can(user, "master.edit")) return null;

  const run = async () => {
    setBusy(true);
    setError("");
    try {
      await api.post(`/master/${kind}/${id}/active`, { active: false });
      navigate(
        kind === "vendors" ? "/purchase?tab=vendors" : "/inventory?tab=stock",
      );
    } catch (e) {
      setError(problem(e));
      setBusy(false);
    }
  };

  return (
    <>
      <Button
        color="error"
        variant="outlined"
        startIcon={<ArchiveIcon />}
        onClick={() => {
          setError("");
          setOpen(true);
        }}
      >
        Archive
      </Button>
      <Dialog open={open} onClose={busy ? undefined : () => setOpen(false)}>
        <DialogTitle>Archive {name}?</DialogTitle>
        <DialogContent dividers>
          {error ? (
            <Alert severity="error">{error}</Alert>
          ) : (
            <Typography>
              It can no longer be used for new requests and RFQs. The old orders
              stay, and you can restore it later.
            </Typography>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)} disabled={busy}>
            {error ? "Close" : "Keep it"}
          </Button>
          {!error && (
            <Button
              color="error"
              variant="contained"
              onClick={run}
              disabled={busy}
            >
              {busy ? "Archiving..." : "Archive"}
            </Button>
          )}
        </DialogActions>
      </Dialog>
    </>
  );
}

export function ArchivedButton({ kind, onRestored }) {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!can(user, "master.edit")) return null;

  const load = async () => {
    try {
      setRows((await api.get("/master/archived")).data[kind]);
    } catch (e) {
      setError(problem(e));
    }
  };
  const restore = async (id) => {
    setBusy(true);
    setError("");
    try {
      await api.post(`/master/${kind}/${id}/active`, { active: true });
      await load();
      onRestored?.();
    } catch (e) {
      setError(problem(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Button
        variant="outlined"
        startIcon={<UnarchiveIcon />}
        onClick={() => {
          setRows(null);
          setError("");
          setOpen(true);
          load();
        }}
      >
        Archived
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>Archived {kind}</DialogTitle>
        <DialogContent dividers>
          {error && <Alert severity="error">{error}</Alert>}
          {!rows && !error && <CircularProgress />}
          {rows?.length === 0 && (
            <Typography color="text.secondary">
              There are no archived {kind}.
            </Typography>
          )}
          <Stack spacing={1}>
            {rows?.map((r) => (
              <Box
                key={r.id}
                sx={{ display: "flex", alignItems: "center", gap: 2 }}
              >
                <Typography sx={{ flexGrow: 1 }}>{r.name}</Typography>
                <Button
                  size="small"
                  variant="outlined"
                  disabled={busy}
                  onClick={() => restore(r.id)}
                >
                  Restore
                </Button>
              </Box>
            ))}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>Close</Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
