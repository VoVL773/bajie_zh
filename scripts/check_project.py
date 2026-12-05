"""Run repeatable checks using the project Python; optionally render Isaac frames."""
import argparse
import ast
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description='验证 Python/JavaScript、自动化测试和 USD 场景')
    parser.add_argument('--isaac', action='store_true', help='另启动 Isaac Sim 无窗口运行 60 帧')
    args = parser.parse_args()
    reports = ROOT/'reports'
    reports.mkdir(exist_ok=True)
    report = {'time': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(), 'checks': []}
    env = os.environ.copy()
    env.pop('PYTHONPATH', None)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    log_path = reports/'project-check.log'
    commands = [('Python 自动化测试', [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v']),
                ('JavaScript 自动化测试', ['node', '--test', *[str(p.relative_to(ROOT)) for p in sorted((ROOT/'tests').glob('test_*.js'))]]),
                ('USD 场景离线验证', [sys.executable, 'scripts/validate_scene.py'])]
    if args.isaac:
        commands.append(('Isaac Sim 60 帧', ['bash', 'scripts/start_sim.sh', '--headless', '--frames', '60']))
    with log_path.open('w') as log:
        try:
            sources = [*(ROOT/'scripts').rglob('*.py'), *(ROOT/'tests').glob('*.py')]
            for path in sources:ast.parse(path.read_text(), filename=str(path))
            report['checks'].append({'name': 'Python 语法检查', 'passed': True, 'files': len(sources)})
        except SyntaxError as error:
            report['checks'].append({'name': 'Python 语法检查', 'passed': False, 'error': str(error)})
        for path in sorted((ROOT/'web').glob('*.js')):
            commands.insert(0, ('JS 语法：'+path.name, ['node', '--check', str(path.relative_to(ROOT))]))
        for name, command in commands:
            print('检查：'+name, flush=True)
            log.write('\n'+name+'\n'+repr(command)+'\n');log.flush()
            started=time.monotonic()
            output_start=log.tell()
            try:
                if not shutil.which(command[0]):raise FileNotFoundError(command[0])
                result=subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=180)
                row={'name':name, 'passed':result.returncode==0, 'exit_code':result.returncode}
                if name == 'Isaac Sim 60 帧':
                    log.flush()
                    with log_path.open() as output:
                        output.seek(output_start)
                        completed = 'SCENE_COMPLETE: 60 frames' in output.read()
                    row['completed_60_frames'] = completed
                    row['passed'] = row['passed'] and completed and not (reports/'isaac-error.txt').exists()
            except (OSError, subprocess.TimeoutExpired) as error:
                row={'name':name,'passed':False,'error':str(error)}
            row['seconds']=round(time.monotonic()-started,2)
            report['checks'].append(row)
            print(('  PASS' if row['passed'] else '  FAIL（见日志）'), flush=True)
    report['passed']=all(row['passed'] for row in report['checks'])
    (reports/'project-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print('日志：'+str(log_path))
    print('结果：'+str(reports/'project-check.json'))
    return 0 if report['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
