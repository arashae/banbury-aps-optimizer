from __future__ import annotations

import time
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .core import Job, SolveResult, generate_jobs, machine_duration, transition_setup
from .plant_rules import resolved_plant_rules
from .preprocess import feasible_machines


class Builder:
    def __init__(self):
        self.names=[]; self.lb=[]; self.ub=[]; self.integer=[]; self.c=[]
        self.rows=[]; self.cols=[]; self.vals=[]; self.clb=[]; self.cub=[]
    def var(self,name,lb=0,ub=np.inf,integer=False,obj=0):
        i=len(self.names); self.names.append(name); self.lb.append(lb); self.ub.append(ub)
        self.integer.append(1 if integer else 0); self.c.append(obj); return i
    def add(self,co,lb=-np.inf,ub=np.inf):
        r=len(self.clb)
        for k,v in co.items():
            if abs(v)>0: self.rows.append(r); self.cols.append(k); self.vals.append(float(v))
        self.clb.append(lb); self.cub.append(ub)
    def eq(self,co,rhs): self.add(co,rhs,rhs)
    def le(self,co,rhs): self.add(co,-np.inf,rhs)
    def ge(self,co,rhs): self.add(co,rhs,np.inf)
    def build(self):
        A=coo_matrix((self.vals,(self.rows,self.cols)),shape=(len(self.clb),len(self.names))).tocsr()
        return (np.asarray(self.c,float),np.asarray(self.integer,np.int8),
                Bounds(np.asarray(self.lb,float),np.asarray(self.ub,float)),
                LinearConstraint(A,np.asarray(self.clb,float),np.asarray(self.cub,float)))


def _reach(n:int, precedence:List[Tuple[str,str]], jid:Dict[str,int]):
    succ={i:[] for i in range(n)}
    for u,d in precedence:
        if u in jid and d in jid: succ[jid[u]].append(jid[d])
    cache={}; visiting=set()
    def dfs(i):
        if i in cache: return cache[i]
        if i in visiting: raise ValueError('Cycle in technology precedence graph')
        visiting.add(i); out=set()
        for d in succ[i]: out.add(d); out.update(dfs(d))
        visiting.remove(i); cache[i]=out; return out
    for i in range(n): dfs(i)
    return cache


def _windows(jobs,plant,scenario,fixed):
    shifts=scenario['shifts']; elig={}; dur={}; opts={}; es={}; ee={}; ls={}; le={}; sub={}; eub={}
    stats={'pruned_machine_no_window':0,'pruned_shift_no_fit':0}
    for i,j in enumerate(jobs):
        spec=fixed.get(j.id,{})
        fm=str(spec['machine']) if 'machine' in spec else None
        fs=float(spec['start_sec']) if 'start_sec' in spec else None
        machines=feasible_machines(j,plant,scenario)
        if fm is not None: machines=[m for m in machines if m==fm]
        kept=[]
        for m in machines:
            d=machine_duration(j,m,plant); ids=[]; starts=[]; latest=[]
            for si,sh in enumerate(shifts.get(m,[])):
                lo=max(float(sh['start_sec']),float(j.release_sec)); hi=float(sh['end_sec'])-d
                if lo>hi+1e-9: stats['pruned_shift_no_fit']+=1; continue
                if fs is not None and not(lo-1e-9<=fs<=hi+1e-9): continue
                ids.append(si); starts.append(fs if fs is not None else lo); latest.append(fs if fs is not None else hi)
            if not ids: stats['pruned_machine_no_window']+=1; continue
            kept.append(m); dur[i,m]=d; opts[i,m]=ids
            es[i,m]=min(starts); ee[i,m]=min(starts)+d; ls[i,m]=max(latest); le[i,m]=max(latest)+d
        elig[i]=kept; sub[i]=max((ls[i,m] for m in kept),default=0); eub[i]=max((le[i,m] for m in kept),default=0)
    stats['feasible_assignments']=sum(map(len,elig.values())); stats['feasible_shift_choices']=sum(map(len,opts.values()))
    return elig,dur,opts,es,ee,ls,le,sub,eub,stats


def solve(plant:Dict[str,Any],scenario:Dict[str,Any])->SolveResult:
    t0=time.time(); jobs,precedence,_,warnings=generate_jobs(plant,scenario)
    if not jobs: return SolveResult('NO_JOBS',True,0,0,0,'No production jobs requested',[],[],{'warnings':warnings})
    H=int(scenario['horizon_sec']); rules=plant['rules']; w=plant.get('objective_weights',{}); shifts=scenario['shifts']
    jid={j.id:i for i,j in enumerate(jobs)}; machines=list(plant['machines']); fixed={str(k):dict(v) for k,v in scenario.get('fixed_jobs',{}).items()}
    reach=_reach(len(jobs),precedence,jid)
    elig,dur,opts,es,ee,ls,le,sub,eub,prep=_windows(jobs,plant,scenario,fixed)
    for i,j in enumerate(jobs):
        if not elig[i] and j.mandatory: raise ValueError(f'Mandatory job {j.id}/{j.compound} has no feasible machine-window')
        if j.id in fixed and not elig[i]: raise ValueError(f'Fixed job {j.id} has no feasible requested window')

    b=Builder(); p={}; s={}; e={}; tard={}; x={}; z={}
    for i,j in enumerate(jobs):
        p[i]=b.var(f'present[{j.id}]',1 if j.mandatory else 0,1)
        miss=b.var(f'miss[{j.id}]',0,0 if j.mandatory else 1,obj=float(w.get('unmet_batch',1e7))*j.qty); b.eq({p[i]:1,miss:1},1)
        s[i]=b.var(f'start[{j.id}]',0,sub[i]); e[i]=b.var(f'end[{j.id}]',0,eub[i]); tard[i]=b.var(f'tard[{j.id}]',0,H,obj=float(w.get('tardiness_sec',20)))
        if not elig[i]: b.eq({p[i]:1},0); b.eq({s[i]:1},0); b.eq({e[i]:1},0); b.eq({tard[i]:1},0); continue
        b.le({s[i]:1,p[i]:-sub[i]},0); b.le({e[i]:1,p[i]:-eub[i]},0)
        if j.release_sec: b.ge({s[i]:1,p[i]:-float(j.release_sec)},0)
        asum={p[i]:-1}; deq={e[i]:1,s[i]:-1}
        for m in elig[i]:
            pen=0.0
            if j.compound=='BINVX' and m=='C': pen+=float(w.get('emergency_assignment',2e5))*j.qty
            if j.compound_type=='Line Rework' and m=='B': pen+=float(w.get('emergency_assignment',2e5))*j.qty
            x[i,m]=b.var(f'assign[{j.id},{m}]',0,1,obj=pen); asum[x[i,m]]=1; deq[x[i,m]]=-dur[i,m]
            ssum={x[i,m]:-1}
            for si in opts[i,m]:
                sh=shifts[m][si]; zz=b.var(f'shift[{j.id},{m},{si}]',0,1,integer=True); z[i,m,si]=zz; ssum[zz]=1
                lo=max(float(sh['start_sec']),float(j.release_sec)); endub=float(sh['end_sec'])
                b.ge({s[i]:1,zz:-lo},0)
                relax=max(0.0,eub[i]-endub); b.le({e[i]:1,zz:relax},endub+relax)
            b.eq(ssum,0)
        b.eq(asum,0); b.eq(deq,0)
        if j.due_sec is not None:
            M=max(1.0,eub[i]+j.age_after_sec); b.ge({tard[i]:1,e[i]:-1,p[i]:-M},j.age_after_sec-float(j.due_sec)-M)
        else: b.eq({tard[i]:1},0)

    cmax=b.var('makespan',0,H,obj=float(w.get('makespan_sec',1)))
    for i in range(len(jobs)): b.ge({cmax:1,e[i]:-1},0)

    avoid=set(rules.get('avoid_consecutive_on_A',[])); src={}; snk={}; use={}
    naive=kept=pprec=ptime=pfixed=0
    for m in machines:
        cand=[i for i in range(len(jobs)) if (i,m) in x]; naive+=len(cand)*max(0,len(cand)-1)
        if not cand: continue
        use[m]=b.var(f'use[{m}]',0,1); sm={use[m]:-1}; tm={use[m]:-1}
        for i in cand:
            src[m,i]=b.var(f'src[{m},{jobs[i].id}]',0,1); snk[m,i]=b.var(f'snk[{m},{jobs[i].id}]',0,1); sm[src[m,i]]=1; tm[snk[m,i]]=1
        b.eq(sm,0); b.eq(tm,0); b.le({use[m]:1,**{x[i,m]:-1 for i in cand}},0); b.le({**{x[i,m]:1 for i in cand},use[m]:-len(cand)},0)
        inc={i:{src[m,i]:1,x[i,m]:-1} for i in cand}; out={i:{snk[m,i]:1,x[i,m]:-1} for i in cand}
        for i in cand:
            for j in cand:
                if i==j: continue
                if i in reach.get(j,set()): pprec+=1; continue
                fi=fixed.get(jobs[i].id,{}); fj=fixed.get(jobs[j].id,{})
                if fi.get('machine')==m and fj.get('machine')==m and 'start_sec' in fi and 'start_sec' in fj and float(fi['start_sec'])>=float(fj['start_sec']): pfixed+=1; continue
                setup=transition_setup(jobs[i],jobs[j],m,plant)
                if ee[i,m]+setup>ls[j,m]+1e-9: ptime+=1; continue
                obj=float(w.get('setup_sec',.05))*setup
                if m=='A' and jobs[i].compound in avoid and jobs[j].compound in avoid: obj+=float(w.get('heavy_adjacency',50000))
                a=b.var(f'arc[{m},{jobs[i].id}->{jobs[j].id}]',0,1,integer=True,obj=obj); kept+=1; inc[j][a]=1; out[i][a]=1
                b.le({a:1,x[i,m]:-1},0); b.le({a:1,x[j,m]:-1},0); M=max(1.0,eub[i]+setup); b.ge({s[j]:1,e[i]:-1,a:-M},setup-M)
        for i in cand: b.eq(inc[i],0); b.eq(out[i],0)

    resolved_rules = resolved_plant_rules(plant); special=set(resolved_rules.special_final_compounds); sep=resolved_rules.special_final_separation_sec; seen=set()
    for uid,did in precedence:
        if uid not in jid or did not in jid: continue
        u,d=jid[uid],jid[did]
        if (u,d) in seen: continue
        seen.add((u,d)); b.le({p[d]:1,p[u]:-1},0); lag=sep if jobs[u].compound==jobs[d].compound and jobs[u].compound in special else int(jobs[u].age_after_sec)
        M=max(1.0,eub[u]+lag); b.ge({s[d]:1,e[u]:-1,p[d]:-M},lag-M)

    for job_id,spec in fixed.items():
        if job_id not in jid: warnings.append(f'fixed_jobs refers to unknown generated job id {job_id}'); continue
        i=jid[job_id]; b.eq({p[i]:1},1)
        if 'start_sec' in spec: b.eq({s[i]:1},float(spec['start_sec']))
        if 'machine' in spec:
            m=str(spec['machine'])
            if (i,m) not in x: raise ValueError(f'Fixed job {job_id} requests infeasible machine {m}')
            b.eq({x[i,m]:1},1)

    c,integrality,bounds,constraints=b.build(); res=milp(c=c,integrality=integrality,bounds=bounds,constraints=constraints,options={'time_limit':float(scenario.get('solver_time_limit_sec',120)),'mip_rel_gap':float(scenario.get('mip_rel_gap',.02)),'presolve':True,'disp':bool(scenario.get('solver_log',False))}); elapsed=time.time()-t0
    model={'variables':len(b.names),'binary_variables':int(np.count_nonzero(integrality)),'constraints':len(b.clb),'nonzeros':len(b.vals),'naive_directed_arcs':naive,'kept_directed_arcs':kept,'pruned_arcs_precedence':pprec,'pruned_arcs_time_windows':ptime,'pruned_arcs_fixed_order':pfixed,**prep}
    if res.x is None: return SolveResult(f'STATUS_{res.status}',False,None,None,elapsed,str(res.message),[],[],{'engine':'highs_milp_v3','warnings':warnings,'n_jobs':len(jobs),'model_size':model})

    sol=res.x; schedule=[]; uns=[]
    for i,j in enumerate(jobs):
        if sol[p[i]]<=.5: uns.append({'job_id':j.id,'compound':j.compound,'qty':j.qty,'product':j.product,'reason':'capacity/objective'}); continue
        m=next((mm for mm in elig[i] if sol[x[i,mm]]>.5),None); st=float(sol[s[i]]); en=float(sol[e[i]]); si=None
        if m is not None: si=next((k for k in opts[i,m] if sol[z[i,m,k]]>.5),None)
        schedule.append({'job_id':j.id,'product':j.product,'stage':j.stage_index+1,'compound':j.compound,'type':j.compound_type,'qty_batches':j.qty,'machine':m,'shift_index':si,'start_sec':round(st,3),'end_sec':round(en,3),'duration_sec':round(en-st,3),'ready_after_age_sec':round(en+j.age_after_sec,3),'due_sec':j.due_sec,'tardiness_sec':round(float(sol[tard[i]]),3),'source':j.source,'fixed':j.id in fixed})
    schedule.sort(key=lambda r:(r['machine'] or 'Z',r['start_sec'],r['compound']))
    bym={}
    for m in machines:
        rr=[r for r in schedule if r['machine']==m]; proc=sum(r['duration_sec'] for r in rr); avail=sum(max(0,int(sh['end_sec'])-int(sh['start_sec'])) for sh in shifts.get(m,[])); bym[m]={'jobs':len(rr),'processing_sec':round(proc,3),'available_sec':avail,'processing_utilization':round(proc/avail,4) if avail else 0}
    req=sum(j.qty for j in jobs); miss=sum(r['qty'] for r in uns); total_tard=sum(r['tardiness_sec'] for r in schedule); max_end=max((r['end_sec'] for r in schedule),default=0); gap=getattr(res,'mip_gap',None); gap=float(gap) if gap is not None and np.isfinite(gap) else None
    status={0:'OPTIMAL',1:'LIMIT_REACHED',2:'INFEASIBLE',3:'UNBOUNDED',4:'ERROR'}.get(int(res.status),f'STATUS_{res.status}')
    return SolveResult(status,True,float(res.fun) if res.fun is not None else None,gap,elapsed,str(res.message),schedule,uns,{'engine':'highs_milp_v3','n_jobs':len(jobs),'scheduled_jobs':len(schedule),'unscheduled_jobs':len(uns),'requested_batches':req,'unscheduled_batches':miss,'service_level_batches':round((req-miss)/req,5) if req else 1.0,'total_tardiness_sec':round(total_tard,3),'makespan_sec':round(max_end,3),'by_machine':bym,'warnings':warnings,'model_size':model})