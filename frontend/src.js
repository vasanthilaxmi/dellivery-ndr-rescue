import { createApp, h } from "vue/dist/vue.esm-browser.prod.js";
const paths = {
  box: "M3 7 12 2 21 7v10l-9 5-9-5z M3 7l9 5 9-5M12 12v10M7.5 4.5l9 5v4",
  send: "M3 3l18 9-18 9 3-9zM6 12h15",
  plus: "M12 5v14 M5 12h14",
  tick: "m4 12 5 5L20 6",
  time: "M12 6v6l4 2M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0",
  chat: "M21 12a9 9 0 0 1-13 8l-5 1 1-5a9 9 0 1 1 17-4M8 10h8M8 14h5",
  warn: "M12 8v5M12 16v.1M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0",
  route: "M3 12h13m-4-4 4 4-4 4 M21 5v14",
};
const eventNames = {
  NDR_RECEIVED: ["box", "Failed delivery received"],
  chat_started: ["chat", "Chat started"],
  slot_proposed: ["time", "New slot proposed"],
  address_proposed: ["chat", "Address correction awaiting confirmation"],
  address_verified: ["tick", "Address update verified in TMS"],
  prepaid_proposed: ["chat", "Online payment offered"],
  prepaid_verified: ["tick", "Payment link requested in TMS"],
  rto_proposed: ["chat", "Return awaiting confirmation"],
  rto_verified: ["tick", "Return verified in TMS"],
  address_proposal_withdrawn: ["route", "Address proposal withdrawn"],
  reattempt_proposal_withdrawn: ["route", "Slot proposal withdrawn"],
  prepaid_proposal_withdrawn: ["route", "Payment proposal withdrawn"],
  rto_proposal_withdrawn: ["route", "Return proposal withdrawn"],
  shipment_review: ["warn", "Shipment changed · staff check needed"],
  tms_write_rejected: ["warn", "Update rejected by TMS"],
  pincode_rejected: ["warn", "Pincode check failed"],
  slot_day_requested: ["time", "Time window received · waiting for a date"],
  ai_day_requested: ["time", "Time window received · waiting for a date"],
  slot_window_requested: ["time", "Day received · waiting for a slot"],
  staff_takeover: ["route", "Staff took over the chat"],
  reminder_sent: ["chat", "Reminder sent"],
  no_response: ["route", "No reply · sent to staff"],
  delivery_confirmed: ["tick", "Delivered according to TMS"],
  customer_confirmed: ["tick", "Customer confirmed"],
  write_unverified: ["warn", "Write unverified · checking TMS"],
  reattempt_verified: ["tick", "Re-attempt verified in TMS"],
  opt_out_verified: ["tick", "Opt-out verified in TMS"],
  operator_review: ["route", "Sent for human review"],
  retry_escalated: ["warn", "Retries exhausted · sent to staff"],
  complaint: ["warn", "Customer complaint logged"],
  received: ["warn", "Customer says already delivered"],
  shipment_received: ["warn", "Already delivered · staff check needed"],
  shipment_closed: ["warn", "Shipment already closed"],
  redirect: ["chat", "Redirected off-topic message"],
  close_politely: ["route", "Chat closed politely"],
  no_promise: ["warn", "Declined refund or discount request"],
  slot_requested_with_address: ["time", "Slot requested after address update"],
};
const states = {
  open: "Awaiting reply",
  awaiting_confirmation: "Awaiting confirmation",
  processing: "Checking with TMS",
  resolved: "Rescheduled",
  opted_out: "Opted out",
};
const time = (iso) =>
  new Date(iso).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
  });
const dayLabel = (iso) =>
  new Date(iso + "T12:00:00+05:30").toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "Asia/Kolkata",
  });
const readInvitation = () => {
  const params = new URLSearchParams(location.hash.slice(1));
  return { chat: params.get("chat"), ticket: params.get("ticket") };
};
const initialInvitation = readInvitation();
let selected = initialInvitation.chat,
  auth = initialInvitation.ticket;
const labels = {
  en: ["Morning", "Afternoon", "Evening", "Yes, confirm", "Change slot", "Yes", "Send “Yes” again"],
  hi: ["सुबह", "दोपहर", "शाम", "हाँ, पुष्टि करें", "समय बदलें", "हाँ", "फिर “हाँ” भेजें"],
  hinglish: [
    "Subah",
    "Dopahar",
    "Shaam",
    "Haan, confirm",
    "Time badlein",
    "Haan",
    "Phir “Haan” bhejein",
  ],
  ta: ["காலை", "மதியம்", "மாலை", "ஆம், உறுதி", "நேரம் மாற்று", "ஆம்", "மீண்டும் “ஆம்” அனுப்பு"],
};
async function api(url, data, method) {
  const res = await fetch("/api/" + url, {
    headers: {
      "Content-Type": "application/json",
      ...(auth ? { "X-Chat-Ticket": auth } : {}),
    },
    ...(data
      ? {
          method: method || "POST",

          body: JSON.stringify(data),
        }
      : {}),
  });
  const json = await res.json();
  if (!res.ok) throw Error(json.detail || "Could not complete request.");
  return json;
}
const app = createApp({
  data() {
    return {
      config: null,
      guest: !!selected,
      password: "",
      staff: false,
      ops: false,
      cases: [],
      metrics: {},
      search: "",
      filter: "",
      reasonFilter: "",
      languageFilter: "",
      showBrands: false,
      brands: [],
      discoveredBrands: [],
      brandForm: {
        brand: "",
        tone: "polite",
        languages: ["en", "hi", "hinglish", "ta"],
        allowed_actions: ["reattempt", "address", "prepaid", "rto"],
      },
      brandSaved: "",
      invite: "",
      copied: false,
      language: "en",
      reason: "CUSTOMER_NOT_REACHABLE",
      syncing: false,
      chat: null,
      busy: false,
      text: "",
      error: "",
      awb: "",
      drop: false,
      day: "",
      choosing: false,
      pending: null,
    };
  },
  computed: {
    labels() {
      return labels[this.chat?.language] || labels.en;
    },
    filtered() {
      return this.cases.filter(
        (c) =>
          (!this.filter ||
            (this.filter === "human"
              ? c.handled_by === "human"
              : this.filter === "opted_out"
                ? c.stopped || c.state === "opted_out"
                : c.state === this.filter)) &&
          (!this.reasonFilter || c.reason_code === this.reasonFilter) &&
          (!this.languageFilter || c.language === this.languageFilter) &&
          [c.awb, c.brand, c.reason_code, c.language, c.outcome]
            .join(" ")
            .toLowerCase()
            .includes(this.search.trim().toLowerCase()),
      );
    },
    events() {
      return (this.chat?.timeline || [])
        .filter((e) => e.entry_type !== "message" && e.description !== "llm_usage")
        .map((e) => {
          const [icon, label] = eventNames[e.description] || [
            "route",
            e.description.replaceAll("_", " "),
          ];
          return { ...e, icon, label };
        });
    },
    messages() {
      return (
        this.chat?.timeline.filter((e) => e.entry_type === "message") || []
      );
    },
    stopped() {
      return this.chat?.stopped || this.chat?.state === "opted_out";
    },
    done() {
      return this.chat?.state === "resolved";
    },
    human() {
      return this.chat?.handled_by === "human";
    },
    outcomeLabel() {
      return {
        address: "Address updated",
        prepaid: "Payment link requested",
        rto: "Return confirmed",
        reattempt: "Rescheduled",
      }[this.chat?.outcome];
    },
    status() {
      return this.stopped
        ? "Opted out"
        : this.human
          ? "Human review"
          : this.done
            ? this.outcomeLabel || "Resolved"
            : this.chat?.state === "closed"
              ? "Closed"
              : states[this.chat?.state] || "Ready";
    },
  },
  async mounted() {
    this.onHashChange = () => {
      const next = readInvitation();
      if (next.chat !== selected || next.ticket !== auth) location.reload();
    };
    window.addEventListener("hashchange", this.onHashChange);
    try {
      this.config = await api("config");
      this.day = this.config.days[0];
      if (this.guest && this.config.staff) {
        this.error = "This browser is signed in as staff. Use a private window for the customer link.";
        return;
      }
      this.staff = this.config.staff;
      if (this.guest) await this.reload(selected);
      else if (this.staff) await this.dashboard();
      this.timer = setInterval(() => this.refresh(), 4000);
    } catch (e) {
      this.error = e.message;
    }
  },
  beforeUnmount() {
    clearInterval(this.timer);
    window.removeEventListener("hashchange", this.onHashChange);
  },
  methods: {
    time,
    dayLabel,
    async toggleBrands() {
      this.showBrands = !this.showBrands;
      this.brandSaved = "";
      if (this.showBrands) await this.run(this.loadBrands);
    },
    async loadBrands() {
      const d = await api("ops/brands");
      this.brands = d.brands || [];
      this.discoveredBrands = d.discovered || [];
    },
    editBrand(b) {
      this.brandSaved = "";
      this.brandForm = {
        brand: b.brand,
        tone: b.tone,
        languages: [...b.languages],
        allowed_actions: [...b.allowed_actions],
      };
    },
    async saveBrand() {
      await this.run(async () => {
        const name = this.brandForm.brand.trim();
        await api(
          "ops/brands/" + encodeURIComponent(name),
          {
            tone: this.brandForm.tone,
            languages: this.brandForm.languages,
            allowed_actions: this.brandForm.allowed_actions,
          },
          "PUT",
        );
        await this.loadBrands();
        this.brandSaved = "Saved " + name;
      });
    },
    async run(fn) {
      if (this.busy) return;
      this.error = "";
      this.busy = true;
      try {
        await fn();
      } catch (e) {
        this.error = e.message;
      } finally {
        this.busy = false;
      }
    },
    async login() {
      await this.run(async () => {
        await api("login", { password: this.password });
        this.password = "";
        this.staff = true;
        await this.dashboard();
      });
    },
    async logout() {
      await api("logout", {});
      location.reload();
    },
    async dashboard() {
      this.chat = null;
      this.ops = true;
      this.invite = "";
      this.text = "";
      this.pending = null;
      this.drop = false;
      const d = await api("ops");
      this.cases = d.cases;
      this.metrics = d.metrics;
    },
    async refresh() {
      if (this.syncing || this.busy || (!this.staff && !this.guest)) return;
      this.syncing = true;
      try {
        if (this.ops && !this.chat) {
          const d = await api("ops");
          if (!this.busy && this.ops && !this.chat) {
            this.cases = d.cases;
            this.metrics = d.metrics;
          }
        } else if (this.chat) await this.reload(this.chat.id, true);
        if (this.error === "Could not refresh. Retrying…") this.error = "";
      } catch (e) {
        if (e.message === "Please sign in.") location.reload();
        else this.error = "Could not refresh. Retrying…";
      } finally {
        this.syncing = false;
      }
    },
    async reload(id, background = false) {
      const staffMode = this.ops;
      const next = await api((staffMode ? "ops/" : "chat/") + id);
      if (
        background &&
        (this.busy || this.chat?.id !== id || staffMode !== this.ops)
      )
        return;
      const changed =
        this.chat?.timeline.length !== next.timeline.length ||
        this.chat?.id !== id;
      const log = this.$refs.log;
      const followLog = !log || log.scrollHeight - log.scrollTop - log.clientHeight < 48;
      if (next.requested_day && this.config.days.includes(next.requested_day) &&
          (this.chat?.id !== id || next.requested_day !== this.chat?.requested_day))
        this.day = next.requested_day;
      else if (this.chat?.id !== id) this.day = this.config.days[0];
      if (next.stopped || next.state === "closed" || this.chat?.id !== id) this.invite = "";
      this.chat = { ...next, id };
      if (changed)
        this.$nextTick(() => {
          const f = this.$refs.feed;
          if (f) f.scrollTop = f.scrollHeight;
          const timeline = this.$refs.log;
          if (followLog && timeline) timeline.scrollTop = timeline.scrollHeight;
        });
    },
    async view(id) {
      await this.run(async () => {
        this.text = "";
        this.pending = null;
        this.invite = "";
        this.ops = true;
        await this.reload(id);
      });
    },
    async takeover() {
      await this.run(async () => {
        await api("ops/" + this.chat.id + "/takeover", {});
        await this.reload(this.chat.id);
      });
    },
    async copyInvite() {
      if (!this.invite) return;
      try {
        await navigator.clipboard.writeText(this.invite);
        this.error = "";
        this.copied = true;
        setTimeout(() => { this.copied = false; }, 1800);
      } catch {
        this.$refs.linkField?.select();
        this.error = "Copy the selected link using Ctrl+C.";
      }
    },
    async makeInvite() {
      if (!this.staff || !this.ops || this.invite || this.busy) return;
      await this.run(async () => {
        this.copied = false;
        const d = await api("ops/" + this.chat.id + "/invite", {});
        this.invite =
          location.origin + "/#chat=" + this.chat.id + "&ticket=" + d.ticket;
      });
    },
    async start(lost = false, id = "") {
      await this.run(async () => {
        const d = await api("chat", {
          awb: id || null,
          lose_reply: lost,
          reason: this.reason,
          language: this.language,
        });
        this.ops = true;
        this.invite = "";
        this.chat = null;
        this.pending = null;
        this.text = "";
        this.choosing = false;
        this.drop = lost;
        await this.reload(d.conversation_id);
      });
    },
    async chooseLanguage(select) {
      const phrases = {
        auto: "Use automatic language detection",
        en: "Please reply in English",
        hi: "हिंदी में जवाब दें",
        ta: "தமிழில் பதில் சொல்லுங்கள்",
        hinglish: "Hinglish mein reply karo",
      };
      const text = phrases[select.value];
      if (this.busy || !this.chat || this.ops || this.human || this.stopped || !text) return;
      const id = this.chat.id;
      // This preference is a chat message, separate from the unsent draft or booking.
      await this.run(async () => {
        await api("chat/" + id + "/messages", { text, external_id: crypto.randomUUID() });
        if (this.chat?.id === id) await this.reload(id);
      });
      select.value = this.chat?.reply_language || "auto";
    },
    async send(value) {
      if (!this.chat || !value.trim() || this.stopped) return;
      if (this.staff && (!this.ops || !this.human || this.chat.state === "closed")) return;
      if (!this.staff && !this.guest) return;
      await this.run(async () => {
        if (this.staff)
          await api("ops/" + this.chat.id + "/reply", { text: value });
        else {
          if (this.pending?.text !== value)
            this.pending = {
              text: value,
              external_id: crypto.randomUUID(),
              proposal_id: this.chat.proposal_id,
            };
          await api("chat/" + this.chat.id + "/messages", this.pending);
        }
        await this.reload(this.chat.id);
        this.pending = null;
        this.text = "";
        this.choosing = false;
      });
    },
  },
});
app.component("icon", {
  props: ["name", "size"],
  render() {
    return h(
      "svg",
      {
        width: this.size || 20,
        height: this.size || 20,
        viewBox: "0 0 24 24",
        fill: "none",
        stroke: "currentColor",
        "stroke-width": 1.8,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        "aria-hidden": "true",
      },
      [h("path", { d: paths[this.name] })],
    );
  },
});
app.mount("#root");
