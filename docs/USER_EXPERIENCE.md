# Caesar: the user experience I want

A brain-dump file. Nothing here is decided. Write fast and messy, fix it later.
There is no wrong order: put things where they fit, or in the dump section.

## Raw brain dump

Caesar is an on demand agent harness.  As an eg nineer I want to open caser and immeidtly begin playing around, but I also came here for something that can dynamically tailor itself to me without me doing much, I was also advertized "an agent without a harness" expeirence, which I realize is somewhat marketing.  


FUndemntally Caesar should have profiles.  a default profile should be configured for a user.  starting fresh (for the first time) we are building a profile.

A profile corresponds to aAIP procedures and run records.  Right now for AIP 0.9 profile  = the AIP server connected to (this may change as we work aout access controls, and IAM in later versions of AIP, but for now we have it work this way).  
profiles should have names and short descrptions. 

When building a profile we choose
1. which memory/aip server to use and build if it doesn't exist (including the neo4j/relate backend)
2. whether to start
    1. bare - just with the default catalog
    2. distill - point caser at some memory or source system and ask to buiuld additional procdures extending the catalog.
        - default options for claude/codex...etc. sessions. otherwaise can take any arbitrary thing
        - when creating proc dures you should be able to test sutonomiosuly...this whole process should be autonomious without any feedback from users
        - provenance should be tracked and documented in procedure resources/readme.md etc. - aware of the fact that the procdure may end up on a different machine used by a completly different user so revferences and stuff shouyld follow appropraitly to provide context to them reading
        - distill should have optinos for effort "lunch break" (maybe 45 minutes) overnight "6 hours ish", maybe an in between option.  
        - distill should choose a profile anme and descprion.  don't be afraid to get a bit edgy with the name snd it can be gendered.  No worries on that. 
    Readless of what the choose note that you can enter into s "build-myself" mode later - explain how to do that and what it means consicely.  When this happens the styling should chnge in caeser and maybe even the thiny before the ">" or wherever approprate to denote you are in this mode. The styling should be a bit more aggressive, like the dark/trheatening undertones in planet of the apes.  It should als be explained tht you can re-dstill/iterate later to bring through the same menu
    The names "build-myself" and distill may not be great.  find the right anaologious for planet of the apes building their own intelligence in these two scenarios..sticking to that theme
    model configuration and choice re orthognigsl to this but also part of the user experience.  as explained below. 



 When I open Caser for the first time. I should be walked throu a menu of three things


### Model Configuration
First: configure models.  I am a new user so tell me what I need to provide in steps.  keep short an dconsise with intutive menus, Q/A etc. as appropriate.
you shoask for url and token, mention the standard being used (I thin k it is openai's right?  idk) then after that choose model anmes for

building myself (explain in plain english consisely)
general (explain in plain english consisely)
small tasks and subagents (explain in plain english consisely)
decision models (explain in plain english consisely)

have default made up for common providers.  do not make explicit tagged versions if it will become old later....use web search to verify good default choices
stress you can change later by accessessing ....(what they need to do)

### AIP Server Setup
Next.  How do you want to remember things (ellobrate a bit in plain english for a breand new user).  this will be wher/how the neo4j server is stored

1. local file (relate): memory on this machine with \<trade-offs of not having neo4j proper\>
2. local database (neo4j): memory stored locally with \<benifits of not having neo4j proper\>
3. remote managed db (neo4j aura): memory stored and mamanged remotly \<explain costs money allows for collaboration and sharing memory across different machines\>
4. Existing AIP server \<explain\> 

the default I think should be 2.  which would be a local podman setup (I think?  or docker?) in the case of Aura the user should be tols where to go to create acount and where to neter their credentials...rest of this should be setting up for the user. 
-  It should be stressed that a user can moce things around later if they want. migrate up or down.  we should have those abilities

### How to Start
Next the user should be asked how to start. It should be explained a profile will be created now.  basically as covered before
1. bare - just with the default catalog
2. distill - point caser at some memory or source system and ask to buiuld additional procdures extending the catalog.
    - default options for claude/codex...etc. sessions. otherwaise can take any arbitrary thing
    - when creating proc dures you should be able to test sutonomiosuly...this whole process should be autonomious without any feedback from users
    - provenance should be tracked and documented in procedure resources/readme.md etc. - aware of the fact that the procdure may end up on a different machine used by a completly different user so revferences and stuff shouyld follow appropraitly to provide context to them reading
    - distill should have optinos for effort "lunch break" (maybe 45 minutes) overnight "6 hours ish", maybe an in between option.  
    - distill should choose a profile anme and descprion.  don't be afraid to get a bit edgy with the name snd it can be gendered.  No worries on that. 
Readless of what the choose note that you can enter into s "build-myself" mode later - explain how to do that and what it means consicely.  When this happens the styling should chnge in caeser and maybe even the thiny before the ">" or wherever approprate to denote you are in this mode. The styling should be a bit more aggressive, the logo we use  -opur mascot should get a bit more serious and a bit angry undertones. like the dark/trheatening undertones in planet of the apes.  It should als be explained tht you can re-dstill/iterate later to bring through the same menu
The names "build-myself" and distill may not be great.  find the right anaologious for planet of the apes building their own intelligence in these two scenarios..sticking to that theme

It should be stressed users can create as many profiles as they want and change the default or explicitly name the profile theyu want to use when running ceaser

## The feeling

When I use Caesar it should feel like: A bad ass trippy experience full of productivity and a feeling of "Oh my god this is the way it wghould have been done all along". This should feel 1000x better and more efficient and convenient than con ventional coding agent setups. 

maintain a bit of a rebelious personality too think actually caesar in planet of the apes...I mean don't do naything dngerious but don't be afraid to get abit real...if u know what I mean.  that is what I want working with this agent to feel like. not like s0ome polite normal generic agent.  and be anti-AI slop a bit more consise in general.  I want these types of personality traits baked in if that makes se4bnse

## A day in the life

Walk through a real session from the moment I start to the moment I am done:

1. I start it by...
2. I say...
3. It responds by...
4. When it needs me it...
5. When it finishes it...

## Starting and talking to it

- How I launch it:
- What the prompt/screen looks like:
- How I give it a task:
- Slash commands or shortcuts I want:

## What I see while it works

- Progress and status:
- How much detail (quiet vs. verbose):
- How it shows what it is about to do:

## Asking me and getting approval

- What it may do without asking:
- What it must always ask before doing:
- How it asks (wording, format, defaults):

## Mistakes, stuck states and interruptions

- When it is unsure it should:
- When something fails it should:
- How I stop or redirect it (Ctrl-C, escape, up-arrow, etc.):

## Memory and context

- What it should remember between messages:
- What it should remember between sessions:

## Procedures and building myself

- How I want to know which procedure/version (draft vs. published) is running:
- How I want to change how it works:
- How I want to publish and review changes:

## How it talks to me

- Tone:
- Length of replies:
- Formatting (lists, headings, plain text):
- Things it says that annoy me:

## Must-haves

- 

## Nice-to-haves

- 

## Non-goals (what this is NOT)

- 

## Open questions

- 
