"""Independent Windows window; --browser retains the optional browser mode."""
from __future__ import annotations
import socket
import sys
import threading
import time


def find_free_port(start=8787, limit=20):
    for port in range(start, start + limit):
        with socket.socket() as sock:
            try:
                sock.bind(('127.0.0.1', port))
                return port
            except OSError:
                continue
    raise RuntimeError('本地端口均被占用，请先关闭旧工具窗口')


def main():
    from app import paths
    from app.logging_setup import get_logger
    paths.ensure_results_dirs()
    # pythonw has no console streams; uvicorn's formatter needs isatty().
    if sys.stdout is None:
        sys.stdout = open(paths.LOGS_DIR / 'desktop_stdout.log', 'a', encoding='utf-8')
    if sys.stderr is None:
        sys.stderr = open(paths.LOGS_DIR / 'desktop_stderr.log', 'a', encoding='utf-8')
    logger = get_logger()
    if '--self-check' in sys.argv:
        import json
        from app.dictionary import load_dictionary, verify_pack, load_manifest
        from app.validate import validate_response
        from app.repair import repair_model_output, NORMALIZER_VERSION
        from app.explanations import load_explanations
        from app.overview_access import authorized
        d=load_dictionary();verify_pack()
        assert (len(d.objects),len(d.types),len(d.attributes),len(d.rv))==(18,91,58,28)
        assert (paths.frontend_dist()/'index.html').is_file()
        normalized, repairs=repair_model_output({'objects':[{'review_reason':None,'collection':{'unit':None,'evidence':None}}]})
        assert normalized['objects'][0]['collection']['unit']=='' and len(repairs)==3
        help_data=load_explanations()
        assert len(help_data['entries'])==90 and all(a['definition'].strip() for a in d.attributes.values())
        assert (paths.frontend_dist()/'logo.png').is_file()
        from app.runner import AUTHORIZED_MODEL
        from app.review import HUMAN_RELATION_POLICY
        result={'application_version':'4.3.4','human_relation_policy':HUMAN_RELATION_POLICY,'authorized_model':AUTHORIZED_MODEL,'normalizer_version':NORMALIZER_VERSION,'default_pipeline_mode':'single','null_text_normalization':True,'frozen':bool(getattr(sys,'frozen',False)),
          'logo_present':True,
          'progress_gate_locked':not authorized(None),
          'explanation_version':help_data['version'],'explanation_sha256':help_data['sha256'],'explanations':90,'nonempty_A_definitions':58,
          'pack_id':d.version,'pack_sha256':d.pack_sha256,'O':18,'T':91,'A':58,'RV':28,
          'manifest_count':load_manifest().get('active_count'),'frontend_present':True,'model_calls':0}
        (paths.RESULTS_DIR/'self_check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf-8')
        return
    import msvcrt
    lock = open(paths.RESULTS_DIR / 'desktop.lock', 'a+b')
    lock.seek(0)
    if not lock.read(1):
        lock.write(b'0')
        lock.flush()
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        raise RuntimeError('工具已经打开，请使用现有窗口')
    if not (paths.frontend_dist() / 'index.html').exists():
        raise RuntimeError('缺少界面构建文件，请运行安装依赖.cmd')
    from app.runner import recover_interrupted_runs
    recover_interrupted_runs()
    import uvicorn
    port = find_free_port()
    url = f'http://127.0.0.1:{port}'
    server = uvicorn.Server(uvicorn.Config('app.main:app', host='127.0.0.1', port=port,
                                         log_level='warning', timeout_graceful_shutdown=3))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        if not thread.is_alive():
            raise RuntimeError('本地服务启动失败，请查看日志')
        time.sleep(.05)
    else:
        raise RuntimeError('本地服务启动超时')
    logger.info('工具启动：%s，模式%s', url, 'browser' if '--browser' in sys.argv else 'desktop')
    try:
        if '--browser' in sys.argv:
            import webbrowser
            webbrowser.open(url)
            thread.join()
        else:
            import webview
            from app.db import get_db
            window = webview.create_window('LCY的样本识别器', url,
                width=1860, height=950, min_size=(1460,720), background_color='#f3f5f4', confirm_close=False)
            def guard_running():
                active = get_db().query_one("SELECT COUNT(*) c FROM run_item WHERE status='running'")['c']
                if active:
                    window.create_confirmation_dialog('任务尚未结束', '请先取消剩余队列，等待当前请求结束，再关闭窗口。')
                    return False
                # No requests may remain queued when the app closes.
                from app.runner import run_manager
                for row in get_db().query("SELECT run_id FROM run WHERE status IN ('queued','running','paused')"):
                    run_manager.cancel(row['run_id'])
                return True
            from app.desktop_close import DesktopClose
            def close_error():
                logger.error('退出前保存未完成，保留窗口与当前编辑')
                try:
                    window.evaluate_js("alert('保存未完成，窗口已保留。请检查保存提示后重试关闭。')")
                except Exception:
                    pass
            close_handler = DesktopClose(window, guard_running, close_error)
            # Use a named bridge function: pywebview exposes the Python function name.
            def finish_desktop_close(ok, token):
                close_handler.finish(ok, token)
            window.expose(finish_desktop_close)
            window.events.closing += close_handler.request
            window.events.loaded += lambda: logger.info('桌面窗口已加载完成')
            webview.start(gui='edgechromium', private_mode=False,
                          storage_path=str(paths.RESULTS_DIR / 'desktop_profile'))
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        lock.close()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        import traceback
        from app.logging_setup import get_logger
        get_logger().error('启动失败：%s\n%s', exc, traceback.format_exc())
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,
            f'{exc}\n\n请检查 data/logs 中的日志；开发维护入口位于 scripts。', '样本识别工具启动提示', 0x10)
        sys.exit(1)
