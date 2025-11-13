"use client";

import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { createPortal } from "react-dom";

interface ScrollToBottomButtonProps {
  scrollContainerRef?: React.RefObject<HTMLElement | null>;
  sidebarOpen?: boolean;
  isDesktop?: boolean;
}

export function ScrollToBottomButton({ 
  scrollContainerRef,
  sidebarOpen = true,
  isDesktop = true 
}: ScrollToBottomButtonProps) {
  const [showButton, setShowButton] = useState(false);
  const [mounted, setMounted] = useState(false);
  const [actualContainer, setActualContainer] = useState<HTMLElement | null>(null);

  useEffect(() => {
    setMounted(true);
  }, []);

  // Encontra o container real com scroll
  useEffect(() => {
    if (!scrollContainerRef?.current) return;
    
    const findScrollContainer = () => {
      const main = scrollContainerRef.current;
      if (!main) return null;

      // Procura por elementos que podem ter scroll
      const candidates = [
        main.querySelector('[class*="messages"]'),
        main.querySelector('[class*="chat-container"]'),
        main.querySelector('[class*="message-list"]'),
        main.querySelector('[role="log"]'),
        main
      ];

      for (const candidate of candidates) {
        const el = candidate as HTMLElement;
        if (el && el.scrollHeight > el.clientHeight + 10) {
          return el;
        }
      }
      return main;
    };

    const container = findScrollContainer();
    setActualContainer(container);

    // Recheck periodicamente caso o conteúdo carregue depois
    const interval = setInterval(() => {
      const newContainer = findScrollContainer();
      setActualContainer(prev => {
        if (newContainer !== prev) {
          return newContainer;
        }
        return prev;
      });
    }, 1000);

    return () => clearInterval(interval);
  }, [scrollContainerRef]);

  useEffect(() => {
    const container = actualContainer;
    if (!container) return;

    const checkScroll = () => {
      const { scrollTop, scrollHeight, clientHeight } = container as HTMLElement;
      const distanceFromBottom = scrollHeight - scrollTop - clientHeight;
      
      // Mostra o botão se estiver mais de 150px do final E há conteúdo scrollável
      const hasScrollableContent = scrollHeight > clientHeight;
      const isNotAtBottom = distanceFromBottom > 150;
      
      const next = hasScrollableContent && isNotAtBottom;
      setShowButton((prev) => (prev !== next ? next : prev));
    };

    // Executa imediatamente e após um delay para garantir que o conteúdo carregou
    checkScroll();
    setTimeout(checkScroll, 500);
    setTimeout(checkScroll, 1000);

    container.addEventListener("scroll", checkScroll);
    
    // Observer para detectar mudanças no conteúdo (novas mensagens)
    const observer = new MutationObserver(() => {
      checkScroll();
      // Recheck após um pequeno delay para garantir que o DOM atualizou
      setTimeout(checkScroll, 100);
    });
    
    observer.observe(container, { 
      childList: true, 
      subtree: true,
      characterData: true,
      attributes: true
    });

    // Listener para resize da janela
    const handleResize = () => {
      setTimeout(checkScroll, 100);
    };
    window.addEventListener("resize", handleResize);

    return () => {
      container?.removeEventListener("scroll", checkScroll);
      observer.disconnect();
      window.removeEventListener("resize", handleResize);
    };
  }, [actualContainer]);

  const scrollToBottom = () => {
    const container = actualContainer;
    if (!container) return;
    
    container.scrollTo({
      top: container.scrollHeight,
      behavior: "smooth"
    });
  };

  if (!mounted || !showButton) return null;

  const buttonContent = (
    <button
      onClick={scrollToBottom}
      className="group flex items-center justify-center w-10 h-10 rounded-full bg-slate-800/90 border border-slate-700/50 hover:bg-slate-700/90 hover:border-cyan-500/40 transition-all shadow-lg hover:shadow-xl backdrop-blur-sm animate-in fade-in duration-200"
      style={{
        position: "fixed",
        bottom: "140px",
        left: "50%",
        transform: "translateX(-50%)",
        marginLeft: isDesktop && sidebarOpen ? "128px" : "0",
        zIndex: 40
      }}
      title="Ir para o final da conversa"
      aria-label="Rolar para o final"
    >
      <ChevronDown className="w-5 h-5 text-slate-300 group-hover:text-cyan-400 transition-colors" />
    </button>
  );

  return createPortal(buttonContent, document.body);
}
