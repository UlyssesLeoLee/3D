use std::{fs,env};
#[derive(Clone,Debug)]
struct Row { rhs:f64, w:f64, terms:Vec<(usize,[f64;3])> }
#[derive(Clone,Debug)]
struct Problem { n:usize, edges:Vec<(usize,usize,f64)>, rows:Vec<Row>, smooth:f64, ridge:f64, cap:f64 }
fn dot(a:&[f64],b:&[f64])->f64 {a.iter().zip(b).map(|(x,y)|x*y).sum()}
fn read_problem(s:&str)->Result<Problem,String>{
    let mut it=s.split_whitespace();
    fn num<T:std::str::FromStr>(it:&mut std::str::SplitWhitespace<'_>)->Result<T,String>{it.next().ok_or("missing token")?.parse().map_err(|_|"invalid token".into())}
    let n:usize=num(&mut it)?; let ne:usize=num(&mut it)?; let nr:usize=num(&mut it)?;
    let smooth:f64=num(&mut it)?;let ridge:f64=num(&mut it)?;let cap:f64=num(&mut it)?;
    if n==0||n>2_000_000||ne>10_000_000||nr==0||nr>100_000||![smooth,ridge,cap].iter().all(|x|x.is_finite())||smooth<0.||ridge<=0.||cap<=0.{return Err("invalid dimensions or regularization".into())}
    let mut edges=Vec::with_capacity(ne);
    for _ in 0..ne{let i:usize=num(&mut it)?;let j:usize=num(&mut it)?;let w:f64=num(&mut it)?;
        if i>=n||j>=n||i==j||!w.is_finite()||w<=0.{return Err("invalid edge".into())} edges.push((i,j,w));}
    let mut rows=Vec::with_capacity(nr);
    for _ in 0..nr{let rhs:f64=num(&mut it)?;let w:f64=num(&mut it)?;let k:usize=num(&mut it)?;
        if !rhs.is_finite()||!w.is_finite()||w<=0.||k==0||k>3{return Err("invalid observation".into())}
        let mut terms=Vec::new();
        for _ in 0..k{let i:usize=num(&mut it)?;let a:[f64;3]=[num(&mut it)?,num(&mut it)?,num(&mut it)?];
            if i>=n||!a.iter().all(|x|x.is_finite())||terms.iter().any(|(j,_)|*j==i){return Err("invalid coefficient".into())}terms.push((i,a));}
        rows.push(Row{rhs,w,terms});}
    if it.next().is_some(){return Err("trailing input".into())}
    Ok(Problem{n,edges,rows,smooth,ridge,cap})
}
impl Problem{
    fn mul(&self,x:&[f64])->Vec<f64>{
        let mut y:Vec<_>=x.iter().map(|v|self.ridge*v).collect();
        for &(i,j,w) in &self.edges{for c in 0..3{let d=self.smooth*w*(x[3*i+c]-x[3*j+c]);y[3*i+c]+=d;y[3*j+c]-=d;}}
        for r in &self.rows{let v=r.w*r.terms.iter().map(|(i,a)|dot(&x[3*i..3*i+3],a)).sum::<f64>();for (i,a) in &r.terms{for c in 0..3{y[3*i+c]+=v*a[c];}}}
        y
    }
    fn rhs_diag(&self)->(Vec<f64>,Vec<f64>){
        let mut b=vec![0.;3*self.n];let mut d=vec![self.ridge;3*self.n];
        for &(i,j,w) in &self.edges{for c in 0..3{d[3*i+c]+=self.smooth*w;d[3*j+c]+=self.smooth*w;}}
        for r in &self.rows{for (i,a) in &r.terms{for c in 0..3{b[3*i+c]+=r.w*r.rhs*a[c];d[3*i+c]+=r.w*a[c]*a[c];}}}
        (b,d)
    }
    fn loss(&self,x:&[f64])->f64{self.rows.iter().map(|r|{let v=r.terms.iter().map(|(i,a)|dot(&x[3*i..3*i+3],a)).sum::<f64>()-r.rhs;r.w*v*v}).sum()}
    fn solve(&self)->Result<(Vec<f64>,usize,f64),String>{
        let (b,d)=self.rhs_diag();let mut x=vec![0.;b.len()];let mut r=b.clone();let norm=dot(&b,&b).sqrt();
        if norm<1e-14{return Ok((x,0,0.))}
        let mut z:Vec<_>=r.iter().zip(&d).map(|(a,b)|a/b).collect();let mut p=z.clone();let mut rz=dot(&r,&z);
        for it in 1..=1000{
            let ap=self.mul(&p);let denom=dot(&p,&ap);if !denom.is_finite()||denom<=0.{return Err("PCG non-SPD".into())}
            let alpha=rz/denom;for i in 0..x.len(){x[i]+=alpha*p[i];r[i]-=alpha*ap[i];}
            let rel=dot(&r,&r).sqrt()/norm;
            if rel<1e-8{
                let max=x.chunks_exact(3).map(|v|dot(v,v).sqrt()).fold(0.,f64::max);
                if max>self.cap{for a in &mut x{*a*=self.cap/max;}}
                if !x.iter().all(|v|v.is_finite()){return Err("nonfinite solution".into())}
                return Ok((x,it,rel))
            }
            z=r.iter().zip(&d).map(|(a,b)|a/b).collect();let next=dot(&r,&z);let beta=next/rz;
            for i in 0..p.len(){p[i]=z[i]+beta*p[i];}rz=next;
        }
        Err("PCG did not converge".into())
    }
}
fn run()->Result<(),String>{
    let args:Vec<_>=env::args().collect();if args.len()!=3{return Err("usage: ariadne_math_bridge problem.txt delta.txt".into())}
    let p=read_problem(&fs::read_to_string(&args[1]).map_err(|e|e.to_string())?)?;
    let (x,it,rel)=p.solve()?;let before=p.loss(&vec![0.;x.len()]);let after=p.loss(&x);
    if before<=0.||!after.is_finite()||after>=before{return Err("no observation gain".into())}
    let mut out=format!("{}\n",p.n);for v in x.chunks_exact(3){out+=&format!("{:.12} {:.12} {:.12}\n",v[0],v[1],v[2]);}
    fs::write(&args[2],out).map_err(|e|e.to_string())?;
    println!("iterations={it} residual={rel:.3e} observation_loss_before={before:.8} after={after:.8}");Ok(())
}
fn main(){if let Err(e)=run(){eprintln!("{e}");std::process::exit(1)}}
#[cfg(test)] mod tests{use super::*;
    #[test]fn single(){let p=read_problem("1 0 1 1 0.01 10 2 1 1 0 1 0 0").unwrap();let (x,_,_)=p.solve().unwrap();assert!((x[0]-2./1.01).abs()<1e-8);assert_eq!(x[1],0.);}
    #[test]fn barycentric_smoothing(){let p=read_problem("3 2 1 1 0.01 10 0 1 1 1 2 1 3 1 3 0 0.2 0 0 1 0.3 0 0 2 0.5 0 0").unwrap();let (x,_,_)=p.solve().unwrap();assert!(p.loss(&x)<0.01);assert!(x[0]>0.&&x[6]>0.);}
    #[test]fn step_cap(){let p=read_problem("1 0 1 0 0.01 0.5 20 1 1 0 1 0 0").unwrap();let(x,_,_)=p.solve().unwrap();assert!((x[0]-0.5).abs()<1e-8);}
    #[test]fn reject(){assert!(read_problem("1 0 1 1 0 10 2 1 1 0 1 0 0").is_err());}
}
