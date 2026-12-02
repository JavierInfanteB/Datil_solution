import { useState, useRef, useEffect } from "react";
import { Bot, MessageSquare, Send, Sparkles, X, User, PhoneCall, HelpCircle } from "lucide-react";
import { apiRequest } from "../lib/api";
import { useAuthStore } from "../store/auth";

interface ChatMessage {
  id: string;
  sender: "user" | "bot";
  text: string;
  suggestedActions?: string[];
  contactAdvisor?: boolean;
  time: string;
}

interface Props {
  activePortfolioId?: string | null;
}

const QUICK_PROMPTS = [
  "¿Cuál es mi saldo actual?",
  "¿Cuánto ha rendido mi portafolio (TWR)?",
  "¿Qué son los CETES y Bonos M?",
  "¿Qué es la validación de idoneidad?",
  "Quiero contactar a mi asesor",
];

export default function AIChatDrawer({ activePortfolioId }: Props) {
  const [isOpen, setIsOpen] = useState(false);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const user = useAuthStore((s) => s.user);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: "init",
      sender: "bot",
      text: `¡Hola ${user?.fullName?.split(" ")[0] || ""}! Soy tu asistente financiero inteligente de Dátil Solutions. Puedes preguntarme sobre el saldo de tu cartera, métricas de rendimiento, conceptos del mercado o pedirme que te comunique con tu asesor.`,
      suggestedActions: QUICK_PROMPTS.slice(0, 3),
      time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    },
  ]);

  useEffect(() => {
    if (isOpen) {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, isOpen]);

  async function handleSend(textToSend?: string) {
    const text = (textToSend || input).trim();
    if (!text || loading) return;

    const userMsg: ChatMessage = {
      id: Math.random().toString(36).slice(2),
      sender: "user",
      text,
      time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const res = await apiRequest<{
        reply: string;
        suggested_actions: string[];
        contact_advisor: boolean;
        advisor_name?: string;
      }>("/ai/chat", {
        method: "POST",
        body: JSON.stringify({
          message: text,
          portfolio_id: activePortfolioId || null,
          language: "es",
        }),
      });

      const botMsg: ChatMessage = {
        id: Math.random().toString(36).slice(2),
        sender: "bot",
        text: res.reply,
        suggestedActions: res.suggested_actions,
        contactAdvisor: res.contact_advisor,
        time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
      };
      setMessages((prev) => [...prev, botMsg]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: Math.random().toString(36).slice(2),
          sender: "bot",
          text: "Lo siento, hubo un problema al procesar tu consulta. Si necesitas atención inmediata, por favor contacta directamente a tu asesor.",
          time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      {/* Floating Toggle Button */}
      <button
        onClick={() => setIsOpen((prev) => !prev)}
        className="fixed bottom-6 right-6 z-50 flex items-center gap-2 rounded-full bg-blue-600 px-4 py-3 text-white shadow-lg transition-all hover:bg-blue-700 hover:shadow-xl focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
        aria-label="Asistente de IA"
      >
        <Sparkles className="h-5 w-5 text-yellow-300" />
        <span className="text-sm font-medium">Asistente IA</span>
      </button>

      {/* Chat Drawer / Modal */}
      {isOpen && (
        <div className="fixed bottom-20 right-6 z-50 flex h-[520px] w-96 flex-col rounded-2xl border border-slate-200 bg-white shadow-2xl">
          {/* Header */}
          <div className="flex items-center justify-between rounded-t-2xl bg-gradient-to-r from-blue-700 to-indigo-800 px-4 py-3 text-white">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-full bg-white/20">
                <Bot className="h-5 w-5 text-white" />
              </div>
              <div>
                <h3 className="text-sm font-semibold">Asistente Financiero IA</h3>
                <p className="text-[11px] text-blue-200">Dátil Solutions · Consulta segura</p>
              </div>
            </div>
            <button
              onClick={() => setIsOpen(false)}
              className="rounded-lg p-1 text-blue-200 hover:bg-white/10 hover:text-white"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          {/* Messages Area */}
          <div className="flex-1 space-y-3 overflow-y-auto p-4 text-xs">
            {messages.map((m) => (
              <div
                key={m.id}
                className={`flex flex-col ${m.sender === "user" ? "items-end" : "items-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 leading-relaxed ${
                    m.sender === "user"
                      ? "bg-blue-600 text-white rounded-br-xs"
                      : "bg-slate-100 text-slate-800 rounded-bl-xs border border-slate-200"
                  }`}
                >
                  <p className="whitespace-pre-line">{m.text}</p>
                </div>
                <span className="mt-1 text-[10px] text-slate-400">{m.time}</span>

                {/* Contact Advisor Pill */}
                {m.contactAdvisor && (
                  <div className="mt-2 flex items-center gap-1.5 rounded-lg border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-[11px] text-emerald-800">
                    <PhoneCall className="h-3.5 w-3.5" />
                    <span>Solicitud canalizada con tu asesor asignado</span>
                  </div>
                )}

                {/* Suggested Action Chips */}
                {m.suggestedActions && m.suggestedActions.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {m.suggestedActions.map((action, i) => (
                      <button
                        key={i}
                        onClick={() => handleSend(action)}
                        className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] text-blue-700 transition-colors hover:bg-blue-100 hover:border-blue-300"
                      >
                        {action}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {loading && (
              <div className="flex items-center gap-2 text-slate-400">
                <Bot className="h-4 w-4 animate-bounce text-blue-600" />
                <span className="text-[11px]">Consultando datos de cartera...</span>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Quick Prompts Bar */}
          <div className="border-t border-slate-100 bg-slate-50 px-3 py-1.5">
            <div className="flex gap-1.5 overflow-x-auto py-1 scrollbar-none">
              {QUICK_PROMPTS.map((prompt, idx) => (
                <button
                  key={idx}
                  onClick={() => handleSend(prompt)}
                  className="shrink-0 rounded-full bg-white px-2.5 py-0.5 text-[10px] text-slate-600 shadow-xs border border-slate-200 hover:bg-slate-100"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>

          {/* Input Footer */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            className="flex items-center gap-2 border-t border-slate-200 bg-white p-3"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Pregunta sobre saldo, CETES, TWR..."
              className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
            <button
              type="submit"
              disabled={!input.trim() || loading}
              className="flex h-8 w-8 items-center justify-center rounded-xl bg-blue-600 text-white transition-colors hover:bg-blue-700 disabled:bg-slate-300"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </div>
      )}
    </>
  );
}
