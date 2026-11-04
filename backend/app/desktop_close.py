"""Save acknowledgement handshake; closing never implies human confirmation."""
import threading

class DesktopClose:
    def __init__(self, window, can_close, on_error, timeout=30):
        self.window=window
        self.can_close=can_close
        self.on_error=on_error
        self.timeout=timeout
        self.pending=False
        self.allowed=False
        self.generation=0

    def request(self):
        if self.allowed:
            return True
        if self.pending or not self.can_close():
            return False
        self.pending=True
        self.generation+=1
        token=self.generation
        timer=threading.Timer(self.timeout,lambda:self.finish(False,token))
        timer.daemon=True
        timer.start()
        # The native closing event can block the GUI thread. Dispatch JS only
        # after returning False, otherwise WebView2 Invoke can deadlock.
        dispatch=threading.Timer(.05,lambda:self._dispatch(token))
        dispatch.daemon=True
        dispatch.start()
        return False

    def _dispatch(self,token):
        if not self.pending or token!=self.generation:
            return
        try:
            self.window.evaluate_js("""(function(){
                const done=ok=>window.pywebview.api.finish_desktop_close(ok, %d);
                if(typeof window.lcyPrepareClose!=='function'){done(false);return;}
                Promise.resolve(window.lcyPrepareClose()).then(done).catch(()=>done(false));
            })()""" % token)
        except Exception:
            self.finish(False,token)

    def finish(self,ok,token):
        if not self.pending or token!=self.generation:
            return
        self.pending=False
        if ok is not True:
            self.on_error()
            return
        if not self.can_close():
            return
        self.allowed=True
        self.window.destroy()
