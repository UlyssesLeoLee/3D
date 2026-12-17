use std::{fs::File,io::{self,Read,Seek,SeekFrom}};
fn main()->io::Result<()> {
 let path=std::env::args_os().nth(1).ok_or_else(||io::Error::new(io::ErrorKind::InvalidInput,"GLB path required"))?;
 let mut f=File::open(path)?;
 let size=f.metadata()?.len();
 let mut h=[0u8;12]; f.read_exact(&mut h)?;
 let u=|b:&[u8]|u32::from_le_bytes(b.try_into().unwrap());
 let invalid=||io::Error::new(io::ErrorKind::InvalidData,"Invalid GLB");
 if &h[..4]!=b"glTF" || u(&h[4..8])!=2 || u(&h[8..]) as u64!=size {return Err(invalid());}
 let mut pos=12u64; let mut count=0;
 while pos<size {
  let mut c=[0u8;8]; f.read_exact(&mut c)?;
  let n=u(&c[..4]) as u64;
  if n%4!=0 || pos+8+n>size || (count==0 && &c[4..]!=b"JSON") {return Err(invalid());}
  f.seek(SeekFrom::Current(n as i64))?; pos+=8+n; count+=1;
 }
 if count==0 {return Err(invalid());}
 println!("GLB container valid: {size} bytes, {count} chunks");
 Ok(())
}
